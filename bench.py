"""Measure accuracy over many rendered bounces. Slow (renders 3 clips per bounce); resumes where it stopped.

    .venv/bin/python bench.py run --scenes 60     # render, run the pixel stage, keep only the sightings
    .venv/bin/python bench.py run --fast          # the same at 100 to 200 km/h; "report --fast" prints it
    .venv/bin/python bench.py report              # solve them all and print the tables in README.md and docs/measurements.md
    .venv/bin/python bench.py pieces              # our ball finder and triangulation against OpenCV's, on clips/demo
"""
import argparse
import glob
import json
import os
import pickle
import tempfile
import numpy as np
import cv2
import call
import synth
import vision
from model import margin, project, reach, triangulate, undistort

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = f"{HERE}/bench"
FAST = (28, 55)                            # m/s along the ground: 100 to 200 km/h
DIST = [2, 5, 10, 15, 20, 30, 50, 100]     # mm from the line, used on both sides
PER_RIG = 10                               # bounces filmed before the phones are moved


def run(scenes, store=STORE, speeds=None):
    os.makedirs(store, exist_ok=True)
    for rig_no in range((scenes + PER_RIG - 1) // PER_RIG):
        todo = [i for i in range(rig_no * PER_RIG, min(scenes, (rig_no + 1) * PER_RIG)) if not os.path.exists(f"{store}/{i:03d}.pkl")]
        if not todo:
            continue
        rig = synth.make_rig(np.random.default_rng((6000 if speeds else 5000) + rig_no))
        with tempfile.TemporaryDirectory() as tmp:
            for n, i in enumerate(todo):
                rng = np.random.default_rng(9000 + i)
                d = DIST[i % len(DIST)] * (1 if (i // len(DIST)) % 2 else -1) * rng.uniform(.8, 1.2)
                if n:
                    for c in "ABC":
                        os.path.exists(f"{tmp}/{c}.mp4") and os.remove(f"{tmp}/{c}.mp4")
                synth.make(tmp, d, 1000 + i, rig=rig, lens=n == 0, speed=speeds and rng.uniform(*speeds))
                truth = json.load(open(f"{tmp}/truth.json"))
                try:
                    s, obs = call.observe(tmp)
                except SystemExit as e:
                    s, obs = str(e), None
                with open(f"{store}/tmp", "wb") as f:
                    pickle.dump((truth, s, obs), f)
                os.replace(f"{store}/tmp", f"{store}/{i:03d}.pkl")
                print(i, "ok" if obs else s, flush=True)


def report(store=STORE):
    data = [pickle.load(open(p, "rb")) for p in sorted(glob.glob(f"{store}/*.pkl"))]

    def solve_all(cams=3, **kw):
        rows = []
        for truth, s, obs in data:
            row = dict(d=truth["margin_mm"], call="FAILED", err=np.nan, z=np.nan, sync=np.nan, x=np.nan, simple=np.nan)
            if obs:
                q = [dict(o, flash=None) for o in obs] if kw.get("clap") else obs
                try:
                    r = call.solve(s, q[:cams], kw.get("refine", True))
                    b = np.array([c["bounce_local"] for c in truth["cams"]])[:cams]
                    row.update(call=r["call"], err=r["margin_mm"] - truth["margin_mm"], sd=r["sd_mm"], reach=reach(r["b"]) * 1e3,
                               z=(r["margin_mm"] - truth["margin_mm"]) / r["sd_mm"],
                               simple=margin(r["start"]) * 1e3 - truth["margin_mm"], x=np.mean(r["mark_x_mm"]) - np.mean(truth["mark_x_mm"]),
                               sync=np.abs(r["offsets"] - (b[0] - b)).max() * 1e3)
                except SystemExit as e:
                    row["why"] = str(e)
            rows.append(row)
        return rows

    def summary(name, rows):
        e = np.array([q["err"] for q in rows]); ok = np.isfinite(e); a = np.abs(e[ok])
        z = np.array([q["z"] for q in rows])[ok]; sy = np.array([q["sync"] for q in rows])[ok]
        wrong = sum(q["call"] in ("IN", "OUT") and (q["call"] == "IN") != (q["d"] > 0) for q in rows)
        close = sum(q["call"].startswith("TOO") for q in rows)
        print(f"| {name} | {np.median(a):.1f} | {np.percentile(a, 95):.1f} | {a.max():.1f} | {np.median(sy):.2f} | "
              f"{np.mean(np.abs(z) < 1.96):.0%} | {wrong} | {close} | {len(rows) - ok.sum()} |")
        return rows

    print(f"{len(data)} bounces\n\n| setup | median error mm | 95th pct | worst | sync error ms (median) | truth inside 95% bar | wrong calls | too close | no result |\n|---|---|---|---|---|---|---|---|---|")
    main_rows = summary("3 cameras, flash", solve_all())
    summary("3 cameras, clap only", solve_all(clap=True))
    summary("3 cameras, flash, no ball refinement of sync", solve_all(refine=False))
    summary("2 cameras, flash", solve_all(cams=2))
    a = np.abs([q["simple"] for q in main_rows])
    print(f"\nwithout the joint fit (flash sync, triangulate each frame, two parabolas): median {np.nanmedian(a):.1f} mm, "
          f"95th pct {np.nanpercentile(a, 95):.1f}, worst {np.nanmax(a):.1f}")
    e = np.array([q["err"] for q in main_rows])
    print(f"\nmean error {np.nanmean(e):+.1f} mm (bias), along the line {np.nanmedian(np.abs([q['x'] for q in main_rows])):.1f} mm median")
    print("\n| true distance from line | bounces | right | wrong | too close to call |\n|---|---|---|---|---|")
    for lo, hi in ((0, 7), (7, 13), (13, 25), (25, 40), (40, 200)):
        q = [r for r in main_rows if lo <= abs(r["d"]) < hi]
        right = sum(r["call"] == ("IN" if r["d"] > 0 else "OUT") for r in q)
        close = sum(r["call"].startswith("TOO") for r in q)
        print(f"| {lo}-{hi} mm | {len(q)} | {right} | {len(q) - right - close - sum(r['call'] == 'FAILED' for r in q)} | {close} |")
    print("\n| if the real mark is | median error mm | 95th pct | truth inside 95% range | wrong calls |\n|---|---|---|---|---|")
    ok = [r for r in main_rows if "sd" in r]
    for size in (1, .9, .8, 1.1, 1.2):           # a smaller mark reaches less far over the line than the formula says
        d = np.array([r["d"] + (size - 1) * r["reach"] for r in ok]); got = np.array([r["d"] + r["err"] for r in ok]); e = np.abs(got - d)
        wrong = sum(r["call"] in ("IN", "OUT") and (r["call"] == "IN") != (t > 0) for r, t in zip(ok, d))
        print(f"| {size:.0%} of the formula | {np.median(e):.1f} | {np.percentile(e, 95):.1f} | {np.mean(e < 1.96 * np.array([r['sd'] for r in ok])):.0%} | {wrong} |")
    print(f"\nspeeds {min(t['speed'] for t, _, _ in data) * 3.6:.0f} to {max(t['speed'] for t, _, _ in data) * 3.6:.0f} km/h")
    for r in main_rows:
        if "why" in r:
            print("no result:", r["why"])


def pieces():
    """Same frames, same truth: our parts against the ready-made ones."""
    folder = f"{HERE}/clips/demo"
    truth = json.load(open(f"{folder}/truth.json"))
    path = np.array(truth["path"])
    at = lambda tau: np.column_stack([np.interp(tau, path[:, 0], path[:, i]) for i in (1, 2, 3)])
    err = {"ours": [], "HSV threshold + moments": [], "HSV threshold + minEnclosingCircle": [], "HoughCircles": []}
    for name, c in zip("ABC", truth["cams"]):
        clip = f"{folder}/{name}.mp4"
        bg = vision.scan(clip, None)[0]
        ours = dict(zip(*map(list, vision.track(vision.ball_candidates(clip, None, bg)))))
        for t, img in vision.frames(clip):
            tau = t - c["bounce_local"]
            if t not in ours or abs(tau) > .1 or -.006 < tau < .010:
                continue
            x, y = (int(round(v)) for v in ours[t])
            x0, y0 = max(0, x - 40), max(0, y - 40)          # the ready-made finders get told where to look
            crop = img[y0:y + 40, x0:x + 40]
            mask = cv2.inRange(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV), (22, 90, 60), (45, 255, 255))
            found = {"ours": ours[t]}
            blobs = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
            if blobs:
                big = max(blobs, key=cv2.contourArea)
                m = cv2.moments(big)
                if m["m00"]:
                    found["HSV threshold + moments"] = (x0 + m["m10"] / m["m00"], y0 + m["m01"] / m["m00"])
                    found["HSV threshold + minEnclosingCircle"] = np.add(cv2.minEnclosingCircle(big)[0], (x0, y0))
            hough = cv2.HoughCircles(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.HOUGH_GRADIENT_ALT, 1.5, 30, param1=100, param2=.5, minRadius=6, maxRadius=30)
            if hough is not None:
                found["HoughCircles"] = hough[0, 0, :2] + (x0, y0)
            for k in err:
                if k in found:
                    true = project(c["K9"], c["rvec"], c["tvec"], at([tau + c["readout"] * found[k][1] / synth.H]))[0]
                    err[k].append(np.linalg.norm(found[k] - true))
                else:
                    err[k].append(np.nan)
    print("| ball finder | median error px | 95th pct | missed |\n|---|---|---|---|")
    for k, e in err.items():
        print(f"| {k} | {np.nanmedian(e):.2f} | {np.nanpercentile(e, 95):.2f} | {np.mean(np.isnan(e)):.0%} |")

    triangulation(truth, at)


def triangulation(truth, at):
    # triangulation alone: true ball positions, 0.3 px of noise, two and three views
    rng, cams = np.random.default_rng(0), truth["cams"]
    X = at(np.linspace(-.1, .1, 2000))
    seen = np.ones(len(X), bool)                                   # only moments every camera sees: a fast ball is outside some pictures
    for c in cams:
        u, z = project(c["K9"], c["rvec"], c["tvec"], X), (X @ cv2.Rodrigues(np.array(c["rvec"]))[0].T + np.ravel(c["tvec"]))[:, 2]
        seen &= (z > 0) & (u[:, 0] >= 0) & (u[:, 0] < synth.W) & (u[:, 1] >= 0) & (u[:, 1] < synth.H)
    X = X[seen]
    uv = [project(c["K9"], c["rvec"], c["tvec"], X) + rng.normal(0, .3, (len(X), 2)) for c in cams]
    P = [np.hstack([cv2.Rodrigues(np.array(c["rvec"]))[0], np.reshape(c["tvec"], (3, 1))]) for c in cams]
    q = cv2.triangulatePoints(P[0], P[1], undistort(cams[0]["K9"], uv[0]).T, undistort(cams[1]["K9"], uv[1]).T)
    out = {"cv2.triangulatePoints, 2 views (its limit)": (q[:3] / q[3]).T}
    for n in (2, 3):
        out[f"ours, {n} views"] = np.array([triangulate(cams[:n], [u[i] for u in uv[:n]]) for i in range(len(X))])
    print("\n| triangulation | median error mm | 95th pct |\n|---|---|---|")
    for k, Y in out.items():
        e = np.linalg.norm(Y - X, axis=1) * 1e3
        print(f"| {k} | {np.median(e):.2f} | {np.percentile(e, 95):.2f} |")
    print(f"{len(X)} moments seen by every camera")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["run", "report", "pieces"])
    ap.add_argument("--scenes", type=int, default=60)
    ap.add_argument("--fast", action="store_true", help="bounces at 100 to 200 km/h instead of 21 to 58")
    a = ap.parse_args()
    store, speeds = (f"{STORE}/fast", FAST) if a.fast else (STORE, None)
    {"run": lambda: run(a.scenes, store, speeds), "report": lambda: report(store), "pieces": pieces}[a.what]()
