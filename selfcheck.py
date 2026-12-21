"""Checks every stage against known truth on a rendered clip set (made on first run, a few minutes).

    .venv/bin/python selfcheck.py
"""
import copy
import json
import os
import tempfile
import numpy as np
import cv2
import call
import synth
import vision
from model import ball_at, centre, project, triangulate, undistort

HERE = os.path.dirname(os.path.abspath(__file__))
CLIP = f"{HERE}/clips/demo"


def true_offsets(truth):
    b = np.array([c["bounce_local"] for c in truth["cams"]])
    return b[0] - b


def main():
    bad = []

    def check(name, value, limit, unit):
        ok = value < limit
        bad.extend([] if ok else [name])
        print(f"{'ok  ' if ok else 'FAIL'} {name:<52} {value:8.3f} {unit:<3} (limit {limit:g})")

    if not os.path.exists(f"{CLIP}/truth.json"):
        synth.make(CLIP, 20, 1, speed=170 / 3.6)
    truth = json.load(open(f"{CLIP}/truth.json"))
    s, obs = call.observe(CLIP)
    r = call.solve(s, obs)

    # the maths on its own: our projection must equal OpenCV's
    c = truth["cams"][0]; k = c["K9"]
    X = np.random.default_rng(0).uniform(-.5, .5, (50, 3))
    cvp = cv2.projectPoints(X, np.array(c["rvec"]), np.array(c["tvec"]), np.array([[k[0], 0, k[1]], [0, k[0], k[2]], [0, 0, 1.0]]), np.array(k[3:]))[0][:, 0]
    check("projection matches OpenCV", np.abs(cvp - project(k, c["rvec"], c["tvec"], X)).max(), 1e-6, "px")

    off = true_offsets(truth)
    check("sync: flash alone", np.abs(r["offsets_coarse"] - off).max() * 1e3, 2.0, "ms")
    # offset and rolling-shutter speed trade off, so compare what matters: the time given to the ball's own image row
    def timing(q):
        row = [np.mean(o["uv"][np.abs(o["t"] + d - q["b"][2]) < .05, 1]) / synth.H for o, d in zip(obs, q["offsets"])]
        ro = np.array([t["readout"] for t in truth["cams"]])
        e = (q["offsets"] - off) + (q["readout"] - ro) * row
        return np.abs(e - e[0]).max() * 1e3
    check("sync: after the ball refines it", timing(r), .4, "ms")

    for o, c, t in zip(obs, r["cams"], truth["cams"]):
        g = np.stack(np.meshgrid(np.linspace(300, 1620, 7), np.linspace(200, 880, 5)), -1).reshape(-1, 2)
        err = np.linalg.norm(undistort(o["lens"]["K9"], g) - undistort(t["K9"], g), axis=1).mean() * t["K9"][0]
        check(f"calibration: lens {o['name']}, mean ray error", err, 1.5, "px")
        check(f"calibration: camera {o['name']} position", np.linalg.norm(centre(c["rvec"], c["tvec"]) - t["centre"]) * 1e3, 15, "mm")

    path = np.array(truth["path"])
    for o, t in zip(obs, truth["cams"]):
        tau = o["t"] - t["bounce_local"] + t["readout"] * o["uv"][:, 1] / synth.H
        m = (np.abs(tau) < .1) & ((tau < -.003) | (tau > .009))
        P = np.column_stack([np.interp(tau[m], path[:, 0], path[:, i]) for i in (1, 2, 3)])
        e = project(t["K9"], t["rvec"], t["tvec"], P) - o["uv"][m]
        check(f"ball centre in view {o['name']}, median error", np.median(np.linalg.norm(e, axis=1)), .3, "px")

    times = [o["t"] + d + ro * o["uv"][:, 1] / synth.H - r["b"][2] for o, d, ro in zip(obs, r["offsets"], r["readout"])]
    T = np.arange(-.08, -.005, .005)
    T = T[T >= max(tt[0] for tt in times)]                     # a fast ball comes into some views late
    check("triangulation: moments seen by every camera (4 needed)", 4 - len(T), 1, "")
    errs = []
    for tau in T:
        uv = [[np.interp(tau, tt, o["uv"][:, i]) for i in (0, 1)] for o, tt in zip(obs, times)]
        errs.append(triangulate(r["cams"], uv) - [np.interp(tau, path[:, 0], path[:, i]) for i in (1, 2, 3)])
    check("triangulation: ball position, median error", np.median(np.linalg.norm(errs, axis=1)) * 1e3, 5, "mm")

    err = r["margin_mm"] - truth["margin_mm"]
    check("bounce: distance-to-line error", abs(err), 5, "mm")
    check("bounce: error in units of its own error bar", abs(err) / r["sd_mm"], 3, "sd")
    # one bounce can't show that a range is too narrow, so hold it to the one bench.py's 100 bounces were scored with
    check(f"bounce: stated range +/- {call.SURE * r['sd_mm']:.1f} mm, against 10", abs(call.SURE * r["sd_mm"] - 10), 2, "mm")
    check("bounce: width of the mark, error", abs(np.ptp(r["mark_x_mm"]) - np.ptp(truth["mark_x_mm"])), 5, "mm")

    # same pixels, line moved: shifting every measured marker by dy moves the line by -dy
    def moved(dy):
        q = copy.deepcopy(s)
        for p in q["points_mm"].values():
            p[1] += dy - truth["margin_mm"]
        return call.solve(q, obs)["call"]
    got = [moved(dy) for dy in (60, -60, 0)]
    check("calls at +60, -60 and 0 mm: " + " / ".join(got), got != ["IN", "OUT", "TOO CLOSE TO CALL"], 1, "")

    two = call.solve(s, obs[:2])
    check("two cameras only: distance-to-line error", abs(two["margin_mm"] - truth["margin_mm"]), 3 * two["sd_mm"], "mm")
    clap = call.solve(s, [dict(o, flash=None) for o in obs])
    check(f"no flash: {clap['sync']} sync, distance-to-line error", abs(clap["margin_mm"] - truth["margin_mm"]), 3 * clap["sd_mm"], "mm")
    check("no flash: clocks after refinement", timing(clap), .4, "ms")
    try:
        call.solve(s, [dict(o, flash=None, clap=None) for o in obs]); refused = False
    except SystemExit:
        refused = True
    check("refuses to call with no flash and no clap", not refused, 1, "")

    # bad input ends in one plain sentence, not in an error dump
    with tempfile.TemporaryDirectory() as d:
        half = f"{d}/half.mp4"
        with open(f"{CLIP}/A.mp4", "rb") as f, open(half, "wb") as g:
            g.write(f.read(os.path.getsize(f.name) // 2))
        with open(f"{d}/text.mp4", "w") as g:
            g.write("hello")
        crashed = []
        for name, text, do in (("no folder", None, lambda: vision.session(f"{d}/nope")), ("no session", None, lambda: vision.session(d)),
                               ("broken session", "{", lambda: vision.session(d)), ("no points", "{}", lambda: vision.session(d)),
                               ("half a video", None, lambda: vision.scan(half, None)), ("text", None, lambda: vision.scan(f"{d}/text.mp4", None))):
            if text:
                with open(f"{d}/session.json", "w") as g:
                    g.write(text)
            try:
                do(); crashed.append(name)
            except SystemExit:
                pass
            except Exception:
                crashed.append(name)
    check("refuses 6 kinds of bad input " + ", ".join(crashed), len(crashed), 1, "")

    # the replay's ready-made models must sit where the measurements put them
    import replay
    sc = replay.Scene(r, .05, replay.measured_path(obs, r))
    t = r["b"][2] - .06
    _, pr = sc.draw(sc.mark + [.3, -2.5, 1.0], sc.mark + [0, 0, .7], replay.W / 2, t)

    def corners(layer, level):
        img = np.zeros((replay.H, replay.W, 3), np.uint8)
        sc.paste(img, sc.layers[layer])
        v, u = np.nonzero(img.max(2) > level)
        return u, v
    u, v = corners(1, 60)
    middle = np.array([u.min() + u.max() + 1, v.min() + v.max() + 1]) / 2
    check("replay: ball model against the fitted path", np.linalg.norm(middle - pr(ball_at(r["b"], t))[0]), 1.5, "px")
    u, v = corners(0, 120)
    top = pr([*sc.mid, .914])[0]                        # regulation height at the middle of the net
    check("replay: net model against its real height", abs(v[np.abs(u + .5 - top[0]) < 3].min() - top[1]), 2, "px")

    print("\nall good" if not bad else f"\n{len(bad)} FAILED: {', '.join(bad)}")
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
