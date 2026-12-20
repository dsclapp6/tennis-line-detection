"""Render fake phone clips of one bounce, with known truth, to test the real pipeline on real pixels.

    .venv/bin/python synth.py clips/demo --margin-mm 12 --seed 1

Modelled: lens distortion, rolling shutter, motion blur, sensor noise, light flicker, ball shading and
shadow, spin and drag, unsynced clocks that also run at slightly different rates, a torch flash, a clap
delayed by the speed of sound and by audio lag, mismeasured ground markers, H.264 compression, a person
walking behind, and a second ball lying on the ground.
NOT modelled: stabilisation warp, focus changes, tripod shake, ball fuzz/seams, HDR tone mapping.
The truth goes in truth.json, which the pipeline never reads.
"""
import argparse
import json
import os
import av
import cv2
import numpy as np
from board import BOARD, BOARD_H, BOARD_W, GROUND, MARKER
from model import BALL_R, DRAG, G, centre, look_at, project, undistort
from vision import writer

W, H, FPS = 1920, 1080, 240
SUN = np.array([0.35, -0.3, 0.9]) / np.linalg.norm([0.35, -0.3, 0.9])
POINTS = {0: (-.9, -.45), 1: (0, -.5), 2: (.9, -.45), 3: (-.9, .55), 4: (0, .6), 5: (.9, .55)}   # ground marker centres
CLAP = np.array([0.5, 0.3, 1.2])


def simulate(rng, margin, speed=None):
    """Integrate a bounce with drag, spin lift and a spring-like contact. Returns t, positions, truth."""
    vz = -rng.uniform(*((3, 7) if (speed or 0) < 25 else (6, 10)))    # a serve comes down harder
    ang, sp = rng.uniform(0, 2 * np.pi), speed or rng.uniform(4, 15)
    v0 = np.array([sp * np.cos(ang), sp * np.sin(ang), vz])
    r, Tc = BALL_R + rng.uniform(-.0005, .0005), rng.uniform(.004, .006)
    w = rng.normal(size=3); w /= np.linalg.norm(w)
    lift = DRAG * rng.uniform(0, .4)
    drag = DRAG * rng.uniform(.85, 1.15)
    k, damp, mu = (np.pi / Tc) ** 2, 2 * .09 * np.pi / Tc, rng.uniform(.2, .5)

    def acc(p, v):
        s = np.linalg.norm(v)
        a = np.array([0, 0, -G]) - drag * s * v + lift * s * np.cross(w, v)
        if p[2] < r:
            n = max(0., k * (r - p[2]) - damp * v[2])
            h = np.linalg.norm(v[:2])
            a[2] += n
            a[:2] -= mu * n * v[:2] / max(h, .5)
        return a

    def run(p, v, dt_air, T):
        ts, ps, t = [], [], 0.
        while abs(t) < T:
            dt = dt_air if p[2] >= r + .001 or dt_air < 0 else 2e-5
            vm = v + acc(p, v) * dt / 2
            p, v, t = p + vm * dt, v + acc(p + v * dt / 2, vm) * dt, t + dt
            ts.append(t); ps.append(p)
        return ts, ps

    start = np.array([rng.uniform(-.25, .25), 0, r])
    tb, pb = run(start + [0, 0, 1e-9], v0, -2e-4, .45)
    tf, pf = run(start, v0, 2e-4, .3)
    t, p = np.array(tb[::-1] + [0] + tf), np.array(pb[::-1] + [start] + pf)
    c = (p[:, 2] < r) & (t >= 0) & (t < .02)
    a = np.sqrt(r**2 - p[c, 2] ** 2)
    shift = margin - np.max(p[c, 1] + a)
    p[:, 1] += shift
    return t, p, dict(margin_mm=margin * 1e3, r=r, contact_ms=float(np.ptp(t[c]) * 1e3), speed=float(np.linalg.norm(v0)),
                      mark_x_mm=[float(v) for v in (np.min(p[c, 0] - a) * 1e3, np.max(p[c, 0] + a) * 1e3)],
                      mark_y_mm=[float(v) for v in (np.min(p[c, 1] - a) * 1e3, np.max(p[c, 1] + a) * 1e3)])


def make_lens(rng):
    return [rng.uniform(1450, 1650), W / 2 + rng.normal(0, 8), H / 2 + rng.normal(0, 8),
            rng.uniform(-.06, .12), rng.uniform(-.15, .05), rng.normal(0, 3e-4), rng.normal(0, 3e-4)]


def make_rig(rng, n=3):
    """Phones on ~1.5 m tripods spread around the line, 2.5-3.5 m away."""
    cams = []
    for az in (np.array([-90, 30, 150, -30])[:n] + rng.uniform(-15, 15, n)):
        d, a = rng.uniform(2.5, 3.5), np.radians(az)
        R, t = look_at([d * np.cos(a), d * np.sin(a), rng.uniform(1.2, 1.8)], [0, 0, .12])
        cams.append(dict(K9=make_lens(rng), rvec=cv2.Rodrigues(R)[0].ravel(), tvec=t, size=(W, H),
                         readout=rng.uniform(.4, .95) / FPS, exposure=1 / rng.uniform(700, 2000)))
    return cams


def ray_map(k):
    g = np.stack(np.meshgrid(np.arange(W, dtype=float), np.arange(H, dtype=float)), -1)
    return undistort(k, g).reshape(H, W, 2)


def ground_texture(rng, res=.001, half=3.0):
    """Top-down picture of the ground, 1 mm per pixel: court, white line, markers, a stray ball."""
    n = int(2 * half / res)
    img = np.empty((n, n, 3), np.uint8); img[:] = rng.integers(95, 140, 3)
    for s, amp in ((8, 10), (60, 8), (500, 12)):
        img = cv2.addWeighted(img, 1, cv2.resize(rng.integers(0, 2 * amp, (n // s, n // s, 1), np.uint8).repeat(3, 2), (n, n)), 1, -amp)
    px = lambda v: int(round((v + half) / res))
    img[px(0):px(.05)] = 225              # rows run along +y, so markers go in upside down to read correctly from above
    for i, (x, y) in POINTS.items():
        m = cv2.aruco.generateImageMarker(GROUND, i, int(round(MARKER / res)))
        b = int(round((.216 - MARKER) / 2 / res)); m = cv2.copyMakeBorder(m, b, b, b, b, cv2.BORDER_CONSTANT, value=255)
        x0, y0 = px(x) - m.shape[0] // 2, px(y) - m.shape[0] // 2
        img[y0:y0 + len(m), x0:x0 + len(m)] = (20 + m[::-1, :, None] * .82).astype(np.uint8)
    cv2.circle(img, (px(-1.3), px(1.2)), 34, (60, 220, 205), -1)
    return img, px


def background(cam, rays, tex, px, ss=3):
    """What the camera sees with no ball. 3x3 rays per pixel so far ground does not shimmer."""
    R, C = cv2.Rodrigues(cam["rvec"])[0], centre(cam["rvec"], cam["tvec"])
    gx, gy = np.gradient(rays, axis=1), np.gradient(rays, axis=0)
    acc = np.zeros((H, W, 3), np.float32)
    for i in range(ss * ss):
        r = rays + gx * ((i % ss + .5) / ss - .5) + gy * ((i // ss + .5) / ss - .5)
        d = np.dstack([r, np.ones((H, W))]) @ R
        s = np.where(d[..., 2] < -1e-3, -C[2] / np.minimum(d[..., 2], -1e-3), 1e6)
        u, v = (np.clip(px(0) - .5 + (C[k] + d[..., k] * s) * 1000, -1e5, 1e5).astype(np.float32) for k in (0, 1))
        acc += cv2.remap(tex, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(120, 100, 90))
    return (acc / ss**2).astype(np.uint8)


def draw_ball(img, cam, rays, tt, pp, r, T0, flash=1.0, K=10):
    """Ray-trace the ball and its shadow into img. Each pixel averages 4 spots and K instants of its own row's exposure."""
    R, C = cv2.Rodrigues(cam["rvec"])[0], centre(cam["rvec"], cam["tvec"])
    e, ro = cam["exposure"], cam["readout"]
    at = lambda t: np.stack([np.interp(t, tt, pp[:, k]) for k in range(3)], -1)
    ends = at(T0 + np.array([0, e + ro]))
    shadow = ends - SUN * (ends[:, 2:] / SUN[2])
    todo = np.zeros((H, W), np.uint8)             # pixels the ball or its shadow can touch during this frame
    for c in (ends, shadow):
        uv = np.clip(project(cam["K9"], cam["rvec"], cam["tvec"], c), -2000, 4000).round().astype(int).tolist()
        width = 2 * 1.35 * r * cam["K9"][0] / max(.5, np.min(np.linalg.norm(c - C, axis=1))) + 6
        cv2.line(todo, uv[0], uv[1], 1, int(width))
    todo[[0, -1]] = 0; todo[:, [0, -1]] = 0
    ys, xs = np.nonzero(todo)
    if len(ys) == 0:
        return
    q = rays[ys, xs]
    dx, dy = rays[ys, xs + 1] - q, rays[ys + 1, xs] - q
    q = np.stack([q + dx * i + dy * j for i in (-.25, .25) for j in (-.25, .25)], 1)
    d = np.concatenate([q, np.ones(q.shape[:2] + (1,))], -1) @ R                            # pixel, spot, xyz
    d = (d / np.linalg.norm(d, axis=-1, keepdims=True)).astype(np.float32)
    oc = (C - at(T0 + ro * ys[:, None] / H + e * (np.arange(K) + .5) / K)).astype(np.float32)   # pixel, instant, xyz
    sun, C = SUN.astype(np.float32), C.astype(np.float32)
    along = d @ oc.transpose(0, 2, 1)                                                       # pixel, spot, instant
    disc = along**2 - (np.sum(oc**2, -1) - r**2)[:, None]
    s = -along - np.sqrt(np.maximum(disc, 0))
    hit = (disc > 0) & (C[2] + d[..., 2:] * s > 0)
    facing = ((oc @ sun)[:, None] + (d @ sun)[..., None] * s) / r
    light = np.where(hit, .45 + .5 * np.maximum(facing, 0), 0).mean((1, 2))[:, None]
    # shadow: does the line from this spot on the ground to the sun pass through the ball?
    g = d * (-C[2] / np.minimum(d[..., 2:], -1e-3))                                         # ground spot, relative to camera
    w2 = np.sum(g**2, -1)[..., None] + 2 * g @ oc.transpose(0, 2, 1) + np.sum(oc**2, -1)[:, None]
    miss2 = w2 - ((g @ sun)[..., None] + (oc @ sun)[:, None]) ** 2
    keep = np.where(hit, 0, np.where((miss2 < r**2) & (d[..., 2:] < -1e-3), .5, 1)).mean((1, 2))[:, None]
    img[ys, xs] = np.clip(img[ys, xs] * keep + light * np.array([70, 245, 225]) * flash, 0, 255).astype(np.uint8)


def play_clip(path, cam, tex, px, sim, clock, rng, flash_at, clap_at, dur):
    """clock = (master time when recording starts, seconds of real time per second of phone clock)."""
    t, p, r = sim
    start, rate = clock
    rays = ray_map(cam["K9"])
    bg = background(cam, rays, tex, px)
    noise = rng.normal(0, rng.uniform(1.5, 3), (H + 64, W + 64, 3)).astype(np.float32)
    pos, neg = np.clip(noise, 0, 99).round().astype(np.uint8), np.clip(-noise, 0, 99).round().astype(np.uint8)
    o, vs = writer(path, W, H, FPS, 40_000_000)   # what phones use for 240 fps
    aus = o.add_stream("aac", rate=48000)
    ro, e = cam["readout"], cam["exposure"]
    hue, walk = rng.uniform(20, 120, 3), rng.uniform(-400, 400)
    R = cv2.Rodrigues(cam["rvec"])[0]
    horizon = int(np.clip(H / 2 - cam["K9"][0] * np.tan(np.arcsin(-R[2, 2])), 60, H))
    for n in range(int(dur * FPS)):
        T0 = start + n * rate / FPS
        img = cv2.convertScaleAbs(bg, alpha=1 + .02 * np.sin(2 * np.pi * 120 * T0))
        x = int(W / 2 + walk + 500 * (T0 - .4))   # someone walking behind
        cv2.ellipse(img, (x, horizon - 10), (45, 170), 5 * np.sin(6 * T0), 0, 360, hue, -1)
        # torch on for 60 ms, brighter near the middle of the court; each row sees its own part of it
        rows = T0 + ro * np.arange(H) / H
        lit = np.clip((np.minimum(rows + e, flash_at + .06) - np.maximum(rows, flash_at)) / e, 0, 1)
        if lit.any():
            img = np.clip(img * (1 + .35 * lit[:, None, None] * np.hanning(W + 2)[1:-1][None, :, None]), 0, 255).astype(np.uint8)
        if t[0] + .01 < T0 < t[-1] - .01:
            draw_ball(img, cam, rays, t, p, r, T0, 1 + .3 * lit.max())
        j, i = rng.integers(0, 64, 2)
        img = cv2.subtract(cv2.add(img, pos[j:j + H, i:i + W]), neg[j:j + H, i:i + W])
        f = av.VideoFrame.from_ndarray(img, "bgr24"); f.pts = n
        o.mux(vs.encode(f))
    o.mux(vs.encode(None))
    wav = rng.normal(0, .003, int(dur * 48000)).astype(np.float32)
    heard = clap_at + np.linalg.norm(CLAP - centre(cam["rvec"], cam["tvec"])) / 343
    i = int((heard - start) / rate * 48000 + cam["audio_lag"] * 48000)
    tail = np.arange(2400) / 48000
    wav[i:i + 2400] += (rng.normal(0, .35, 2400) * np.exp(-tail / .006)).astype(np.float32)[:max(0, len(wav) - i)]
    for i in range(0, len(wav), 1024):
        f = av.AudioFrame.from_ndarray(wav[None, i:i + 1024], "fltp", "mono"); f.sample_rate, f.pts = 48000, i
        o.mux(aus.encode(f))
    o.mux(aus.encode(None)); o.close()


def lens_clip(path, cam, rng, n=150):
    """The board waved in front of the phone, tilted and moved around the frame."""
    rays = ray_map(cam["K9"]).astype(np.float32)
    noise = rng.normal(0, 2, (H + 64, W + 64)).astype(np.float32)
    tex = cv2.copyMakeBorder(BOARD.generateImage((1080, 1440)), 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)
    tex = cv2.copyMakeBorder((20 + tex * .82).astype(np.uint8), 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=90)
    o, vs = writer(path, W, H, 30, 20_000_000)
    ph, kf = rng.uniform(0, 6.28, 6), rng.uniform(.8, 1.2, 6)
    for i in range(n):
        acc = np.zeros((H, W), np.float32)
        for sub in range(3):                      # 1/200 s of hand-motion blur
            a = (i + sub * .05) / n * 2 * np.pi
            s = np.sin(kf * a * np.array([2, 3, 1.5, 2, 2.5, 1]) + ph)
            z = .40 + .10 * s[2]
            R = cv2.Rodrigues(np.array([.55 * s[3], .55 * s[4], 1.57 + .35 * s[5]]))[0]
            t = np.array([.42 * z * s[0], .20 * z * s[1], z])
            # where each ray meets the board plane, then board metres to texture pixels
            to_tex = np.array([[6000, 0, BOARD_W / 2 * 6000 + 62], [0, 6000, BOARD_H / 2 * 6000 + 62], [0, 0, 1.0]])
            uv = cv2.perspectiveTransform(rays, to_tex @ np.linalg.inv(np.column_stack([R[:, 0], R[:, 1], t])))
            acc += cv2.remap(tex, uv, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=90)
        j, k = rng.integers(0, 64, 2)
        img = np.clip(acc / 3 + noise[j:j + H, k:k + W], 0, 255).astype(np.uint8)
        f = av.VideoFrame.from_ndarray(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), "bgr24"); f.pts = i
        o.mux(vs.encode(f))
    o.mux(vs.encode(None)); o.close()


def make(folder, margin_mm, seed, n_cams=3, speed=None, rig=None, lens=True, flash=True, point_sigma_mm=2.0):
    rng = np.random.default_rng(seed)
    os.makedirs(folder, exist_ok=True)
    cams = rig or make_rig(rng, n_cams)
    tex, px = ground_texture(rng)
    t, p, truth = simulate(rng, margin_mm / 1e3, speed)
    tb = .70                             # master time of first touch
    truth.update(cams=[])
    for name, cam in zip("ABCD", cams):
        cam["audio_lag"] = rng.normal(0, .004)
        clock = (rng.uniform(0, .2), 1 + rng.normal(0, 30e-6))
        if lens:
            lens_clip(f"{folder}/{name}_lens.mp4", cam, rng)
        play_clip(f"{folder}/{name}.mp4", cam, tex, px, (t + tb, p, truth["r"]), clock, rng,
                  .25 if flash else 99, .42, .85)
        truth["cams"].append(dict(K9=list(map(float, cam["K9"])), centre=centre(cam["rvec"], cam["tvec"]).tolist(),
                                  rvec=cam["rvec"].tolist(), tvec=cam["tvec"].tolist(), readout=cam["readout"],
                                  bounce_local=(tb - clock[0]) / clock[1] - cam["exposure"] / 2))
    meas = {str(i): [round(v * 1e3 + rng.normal(0, point_sigma_mm), 1) for v in q] for i, q in POINTS.items()}
    json.dump(dict(simulated=True, points_mm=meas, point_sigma_mm=point_sigma_mm, line_width_mm=50, clap_at_mm=(CLAP * 1e3).tolist()),
              open(f"{folder}/session.json", "w"), indent=1)
    idx = np.abs(t) < .2
    truth["path"] = np.column_stack([t, p])[idx][::5].tolist()
    json.dump(truth, open(f"{folder}/truth.json", "w"))
    return cams


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--margin-mm", type=float, default=20, help="mark past the line's outer edge; negative = out")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--cams", type=int, default=3)
    ap.add_argument("--speed-kmh", type=float, default=170, help="speed along the ground; 170 is a good serve")
    ap.add_argument("--no-flash", action="store_true", help="clap only")
    a = ap.parse_args()
    make(a.folder, a.margin_mm, a.seed, a.cams, a.speed_kmh / 3.6, flash=not a.no_flash)
