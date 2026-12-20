"""Folder of clips in, line call out.

    .venv/bin/python call.py clips/demo

The folder holds one clip per phone (A.mp4, B.mov, ...), one lens-board clip per phone (A_lens.mp4, ...) and
session.json with the measured marker positions. Writes report.json, replay.mp4 and replay.png into it.
See docs/filming.md for how to film.
"""
import argparse
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from math import erf
import cv2
import numpy as np
from scipy.optimize import least_squares
import vision
from model import BALL_R, G, N_BALL, ball_at, centre, footprint, margin, project, reach, triangulate

SURE = 1.96   # standard deviations of daylight needed between the mark and the line's edge to make a call (95%)
MARK_SD = .15   # the mark's size comes from a formula nobody here has measured: allow it to be 15% off (one sd)


def observe(folder):
    """All the pixel work. Per camera: lens, marker pixels, ball track, flash time, clap time."""
    s = json.load(open(f"{folder}/session.json"))
    names = sorted({os.path.splitext(f)[0] for f in os.listdir(folder)
                    if re.fullmatch(r"(?!replay|\.).+(?<!_lens)\.(mp4|mov|m4v)", f, re.I)})
    if len(names) < 2:
        raise SystemExit(f"{folder}: need at least 2 camera clips, found {names}")

    def one(name):
        stem = f"{folder}/{name}"
        clip, fps = vision.find_clip(stem), s.get("fps", {}).get(name)
        L = vision.load_lens(stem)
        bg, ts, small = vision.scan(clip, fps)
        if list(bg.shape[1::-1]) != list(L["size"]):
            raise SystemExit(f"{name}: lens clip is {L['size']} but the play is {bg.shape[1::-1]}. Film both in the same mode.")
        marks = vision.ground_points(bg, L["K9"], stem, s["points_mm"])
        if len(marks) < 4:
            raise SystemExit(f"{name}: found ground markers {sorted(marks)}, need 4. Add the rest by hand: click.py {clip}")
        try:
            t, uv = vision.track(vision.ball_candidates(clip, fps, bg))
        except ValueError as e:
            raise SystemExit(f"{name}: {e}")
        return dict(name=name, clip=clip, fps=float(1 / np.median(np.diff(ts))), fps_override=fps, lens=L, marks=marks,
                    t=t, uv=uv, flash=vision.flash_time(ts, small), clap=None if fps else vision.clap_time(clip))

    with ThreadPoolExecutor(3) as ex:
        return s, list(ex.map(one, names))


def coarse_sync(s, obs, cams):
    """Seconds to add to each clip's clock to match the first clip's, how good that is, and what it came from."""
    if all(o["flash"] is not None for o in obs):
        T, sd, how = [o["flash"] for o in obs], .3 / min(o["fps"] for o in obs), "flash"
    elif all(o["clap"] is not None for o in obs):
        p = np.array(s.get("clap_at_mm", [0, 0, 1000])) / 1e3     # sound needs 3 ms per metre: undo it
        T = [o["clap"] - np.linalg.norm(centre(c["rvec"], c["tvec"]) - p) / 343 for o, c in zip(obs, cams)]
        sd, how = .008, "clap"                                     # phones' sound and picture can disagree by ms
    else:
        raise SystemExit("no flash or clap found in every clip: cannot line up the clocks")
    return np.array([T[0] - t for t in T]), sd, how


def first_bounce(obs, cams, off):
    """Rough 3D path on a shared clock, then the first low point where the ball turns around.
    Returns starting ball parameters for the fit."""
    t0, t1 = max(o["t"][0] + d for o, d in zip(obs, off)), min(o["t"][-1] + d for o, d in zip(obs, off))
    fps = min(o["fps"] for o in obs)
    T = np.arange(t0, t1, 1 / fps)
    if len(T) < 10:
        raise SystemExit("the cameras do not see the ball at the same time for long enough")
    X = np.array([triangulate(cams, [[np.interp(t - d, o["t"], o["uv"][:, k]) for k in (0, 1)] for o, d in zip(obs, off)]) for t in T])
    z = X[:, 2]
    for i in range(4, len(T) - 4):
        lo, hi = max(0, i - 12), i + 13
        if z[i] == z[lo:hi].min() and z[i] < .15 and z[lo:i].max() > z[i] + .04 and z[i:hi].max() > z[i] + .04:
            break
    else:
        raise SystemExit("no bounce seen by all cameras at once (the ball must come down and go up in view of every phone)")
    fits = []
    for m in ((T < T[i] - 1.2 / fps) & (T > T[i] - max(.07, 7 / fps)), (T > T[i] + 1.2 / fps) & (T < T[i] + max(.07, 7 / fps))):
        a = T[m] - T[i]
        Y = X[m] + np.outer(a * a, [0, 0, G / 2])
        fits.append(np.linalg.lstsq(np.column_stack([np.ones_like(a), a]), Y, rcond=None)[0])
    (p, v), (_, w) = fits
    a = np.clip((BALL_R - p[2]) / min(v[2], -.5), -2 / fps, 2 / fps)
    b = np.zeros(N_BALL)
    b[:3] = p[0] + v[0] * a, p[1] + v[1] * a, T[i] + a
    b[3:6], b[6:9], b[15], b[16] = v + [0, 0, -G * a], w, .005, BALL_R
    b[5], b[8] = min(b[5], -.3), max(b[8], .3)
    return b


def solve(s, obs, refine_sync=True):
    """One least-squares fit of everything at once: ball flight on both sides of the bounce, clock offsets,
    rolling-shutter speeds, camera positions, lenses and the true marker positions. Each thing measured
    beforehand enters with its own error bar, so the error bar on the call contains all of them."""
    n = len(obs)
    ids = [i for i in s["points_mm"] if sum(i in o["marks"] for o in obs)]
    meas = np.array([[*s["points_mm"][i], 0][:3] for i in ids], float) / 1e3
    sd_pt = s.get("point_sigma_mm", 3.0) / 1e3
    cams = []
    for o in obs:
        sel = [k for k, i in enumerate(ids) if i in o["marks"]]
        k9 = np.array(o["lens"]["K9"])
        rv, tv = vision.pose(k9, meas[sel], np.array([o["marks"][ids[k]] for k in sel]))
        cams.append(dict(K9=k9, rvec=rv, tvec=tv, sel=sel, pix=np.array([o["marks"][ids[k]] for k in sel]), h=o["lens"]["size"][1]))
        err = np.sqrt(np.mean((project(k9, rv, tv, meas[sel]) - cams[-1]["pix"]) ** 2))
        if err > 12:
            raise SystemExit(f"{o['name']}: marker positions in session.json do not match the picture ({err:.0f} px off)")
    off0, sd_off, how = coarse_sync(s, obs, cams)
    b0 = first_bounce(obs, cams, off0)
    if not refine_sync:
        sd_off = 1e-7
    fps = np.array([o["fps"] for o in obs])
    ro0, sd_ro = .65 / fps, .2 / fps     # phones read the picture out top to bottom in roughly 0.3-1 frame

    i_off, i_ro, i_cam, i_pt = N_BALL, N_BALL + n, N_BALL + 2 * n, N_BALL + 13 * n
    x0 = np.concatenate([b0, off0, ro0, *[np.r_[c["rvec"], c["tvec"], c["K9"][:5]] for c in cams], meas.ravel()])
    prior_sd = np.full(len(x0), np.inf)
    prior_sd[9:15], prior_sd[15], prior_sd[16] = 3.0, .001, .0005     # spin m/s^2, contact s, ball radius m
    prior_sd[i_off], prior_sd[i_ro:i_cam] = 1e-9, sd_ro
    for j, o in enumerate(obs):
        prior_sd[i_cam + 11 * j + 6:i_cam + 11 * j + 11] = o["lens"]["sd"]
    prior_sd[i_pt:] = sd_pt
    has = np.isfinite(prior_sd); has[i_off + 1:i_ro] = False
    prior = x0.copy(); prior[15] = .005

    def unpack(x):
        out = []
        for j, c in enumerate(cams):
            q = x[i_cam + 11 * j:i_cam + 11 * j + 11]
            out.append((np.r_[q[6:], c["K9"][5:]], q[:3], q[3:6]))
        return x[:N_BALL], x[i_off:i_ro], x[i_ro:i_cam], out, x[i_pt:].reshape(-1, 3)

    def when(j, x):   # shared-clock time at which each ball picture was really taken
        return obs[j]["t"] + x[i_off + j] + x[i_ro + j] * obs[j]["uv"][:, 1] / cams[j]["h"]

    def pick(x, keep):
        """Use the flight close to the bounce, minus pictures that straddle the contact itself."""
        sel, w = [], max(.1, 8 / fps.min())
        for j in range(n):
            a = when(j, x) - x[2]
            g = .55 / fps[j] + .0005
            before, after = (a > -w) & (a < -g) & keep[j], (a > x[15] + g) & (a < w) & keep[j]
            if before.sum() < 4 or after.sum() < 4:
                raise SystemExit(f"{obs[j]['name']}: too few sightings of the ball around the bounce ({before.sum()} before, {after.sum()} after)")
            sel.append(before | after)
        return sel

    def ball_res(x, sel):
        b, _, _, cs, _ = unpack(x)
        return [project(*cs[j], ball_at(b, when(j, x)[sel[j]])) - obs[j]["uv"][sel[j]] for j in range(n)]

    def residuals(x, sel, sd_px):
        _, off, ro, cs, pts = unpack(x)
        r = [(q / sd_px[j]).ravel() for j, q in enumerate(ball_res(x, sel))]
        r += [((project(*cs[j], pts[c["sel"]]) - c["pix"]) / .15).ravel() for j, c in enumerate(cams)]
        r.append((x[has] - prior[has]) / prior_sd[has])
        # the flash is seen mid-frame, half a readout after the first row
        r.append((off - off0 - (how == "flash") * (ro[0] - ro0[0] - ro + ro0) / 2)[1:] / sd_off)
        return np.concatenate(r)

    keep = [np.ones(len(o["t"]), bool) for o in obs]
    x, sd_px, slack = x0, np.full(n, .7), np.ones(n)
    for step in range(3):
        sel = pick(x, keep)
        fit = least_squares(residuals, x, args=(sel, sd_px * slack), x_scale="jac", loss="linear" if step == 2 else "soft_l1", max_nfev=60)
        x = fit.x
        if step < 2:
            res = ball_res(x, [np.ones_like(k) for k in keep])
            for j in range(n):
                e = np.linalg.norm(res[j], axis=1)
                sd_px[j] = max(.15, np.median(e[sel[j]]) / 1.18)      # median length -> per-axis sd
                # neighbouring frames err the same way, so n sightings are worth fewer than n: widen to match
                q = res[j][sel[j] & keep[j]]
                rho = np.clip(np.sum(q[1:] * q[:-1]) / np.sum(q * q), 0, .9)
                slack[j] = np.sqrt((1 + rho) / (1 - rho))
                near = np.abs(when(j, x) - x[2]) < .2
                keep[j] &= ~near | (e < 5 * sd_px[j] + .5)
    b, off, ro, cs, pts = unpack(x)
    rms = [float(np.sqrt(np.mean(q**2))) for q in ball_res(x, sel)]
    if max(rms) > 3 or not (b[5] < 0 < b[8]):
        raise SystemExit(f"NO CALL: the views do not agree on one ball path (errors {np.round(rms, 1)} px)")

    C = np.linalg.pinv(fit.jac.T @ fit.jac)
    def slope(f):
        return np.array([(f(b + h) - f(b - h)) / 2e-6 for h in np.eye(N_BALL) * 1e-6])
    d, gd = margin(b), slope(margin)
    sd = float(np.hypot(np.sqrt(gd @ C[:N_BALL, :N_BALL] @ gd), MARK_SD * reach(b)))
    p_in = .5 * (1 + erf(d / sd / np.sqrt(2)))
    fx, fy, fa = footprint(b)
    return dict(call="TOO CLOSE TO CALL" if abs(d) < SURE * sd else "IN" if d > 0 else "OUT",
                margin_mm=d * 1e3, sd_mm=sd * 1e3, p_in=p_in, sync=how, offsets=off, offsets_coarse=off0,
                offset_sd_ms=np.sqrt(np.diag(C)[i_off:i_ro]) * 1e3, readout=ro, ball_rms_px=rms, sightings=[int(q.sum()) for q in sel],
                mark_x_mm=[1e3 * min(fx - fa), 1e3 * max(fx + fa)], mark_y_mm=[1e3 * min(fy - fa), 1e3 * max(fy + fa)],
                speed_kmh=3.6 * np.linalg.norm(b[3:6]), b=b, start=b0,
                cams=[dict(K9=k, rvec=r, tvec=t) for k, r, t in cs], names=[o["name"] for o in obs])


def sentence(r):
    side = "over the line's outer edge" if r["margin_mm"] > 0 else "short of the line's outer edge"
    return f"{r['call']}: mark {abs(r['margin_mm']):.0f} mm {side}, +/- {SURE * r['sd_mm']:.0f} mm (95%)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--no-replay", action="store_true")
    a = ap.parse_args()
    cv2.setNumThreads(4)
    folder = a.folder.rstrip("/")
    s, obs = observe(folder)
    r = solve(s, obs)
    print(sentence(r))
    print(f"  chance it was in {r['p_in']:.1%}   ball {r['speed_kmh']:.0f} km/h   clocks lined up by {r['sync']}, then by the ball itself")
    print(f"  mark spans x {r['mark_x_mm'][0]:.0f} to {r['mark_x_mm'][1]:.0f}, y {r['mark_y_mm'][0]:.0f} to {r['mark_y_mm'][1]:.0f} mm")
    for k, o in enumerate(obs):
        print(f"  {o['name']}: lens fit {o['lens']['rms']:.2f} px, {len(o['marks'])} markers, {r['sightings'][k]} sightings, "
              f"ball fit {r['ball_rms_px'][k]:.2f} px, clock {r['offsets'][k] * 1e3:+.2f} ms")
    json.dump({k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in r.items() if k not in ("cams", "b", "start")},
              open(f"{folder}/report.json", "w"), indent=1)
    if not a.no_replay:
        import replay
        replay.render(folder, s, obs, r)


if __name__ == "__main__":
    main()
