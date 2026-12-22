"""Measures each round's bounce on the 4K original, the way the website would, but with more care.

    ../.venv/bin/python measure.py            (after get.sh; writes work/<key>.json and sheets to look at)

For each round: the court lines are fitted on the bounce frame; every frame nearby is registered onto that frame; the ball is
found as the small bright thing that was not there four frames before and after, starting from a hand-checked guess near the
bounce frame. Then fit.mjs runs the website's own flight fit on those points.
"""
import json, os, sys
import av, cv2, numpy as np
from scipy.optimize import least_squares

HERE = os.path.dirname(os.path.abspath(__file__))
W, S, L = 5.485, 4.115, 23.77
# court lines: (x0, y0, x1, y1, the paint's middle as an offset from the measured edge, inwards)
LINES = [(-W, 0, W, 0, (0, .05)), (-W, L, W, L, (0, -.05)), (-S, 5.485, S, 5.485, (0, .025)), (-S, L - 5.485, S, L - 5.485, (0, -.025)),
         (-W, 0, -W, L, (.025, 0)), (W, 0, W, L, (-.025, 0)), (-S, 0, -S, L, (.025, 0)), (S, 0, S, L, (-.025, 0)), (0, 5.485, 0, L - 5.485, (0, 0))]
BEFORE, AFTER = 24, 12                                                # frames kept on each side of the bounce


def warp(H, p):
    q = np.c_[p, np.ones(len(p))] @ H.T
    return q[:, :2] / q[:, 2:]


def from_corners(c):
    return cv2.getPerspectiveTransform(np.float32([[-W, 0], [W, 0], [W, L], [-W, L]]), np.float32(c)).astype(float)


def frames(path, lo, hi):
    out, ts = [], []
    for i, f in enumerate(av.open(path).decode(video=0)):
        if i > hi: break
        if i >= lo: out.append(f.to_ndarray(format="bgr24")); ts.append(float(f.pts * f.time_base))
    return out, ts


def refine(H, img):
    """Moves the court onto the middle of the white paint, line by line, three times with a narrowing search."""
    g = cv2.GaussianBlur(img.mean(2).astype(np.float32), (3, 3), 0)
    h, w = g.shape
    for reach in (30, 12, 6):
        pts, nrm, obs = [], [], []
        for x0, y0, x1, y1, (dx, dy) in LINES:
            n = max(2, int(np.hypot(x1 - x0, y1 - y0) / .15))
            for f in np.linspace(0, 1, n)[1:-1]:
                P = np.array([x0 + f * (x1 - x0) + dx, y0 + f * (y1 - y0) + dy])
                a, b = warp(H, np.array([P, P + np.array([x1 - x0, y1 - y0]) / np.hypot(x1 - x0, y1 - y0) * .1]))
                if not (40 < a[0] < w - 40 and 40 < a[1] < h - 40): continue
                d = np.array([b[1] - a[1], a[0] - b[0]]) / np.linalg.norm(b - a)     # across the line as drawn
                s = np.arange(-reach, reach + .01, .5)
                prof = cv2.remap(g, (a[0] + s * d[0]).astype(np.float32)[None], (a[1] + s * d[1]).astype(np.float32)[None], cv2.INTER_LINEAR)[0]
                k = int(np.argmax(prof))
                if k < 2 or k > len(s) - 3 or prof[k] - np.median(prof) < 30: continue
                c = prof[k - 1] - 2 * prof[k] + prof[k + 1]
                off = s[k] + (.25 * (prof[k - 1] - prof[k + 1]) / c if c < 0 else 0)
                pts.append(P); nrm.append(d); obs.append(a + off * d)
        pts, nrm, obs = map(np.array, (pts, nrm, obs))
        h0 = H.ravel()[:8] / H[2, 2]
        res = lambda q: np.sum((warp(np.append(q, 1).reshape(3, 3), pts) - obs) * nrm, 1)
        q = least_squares(res, h0, loss="soft_l1", f_scale=1.5, x_scale="jac").x
        H = np.append(q, 1).reshape(3, 3)
    r = res(q)
    return H, dict(points=len(r), median=float(np.median(np.abs(r))), inside=float(np.mean(np.abs(r) < 1.5)))


def register(frames_, k):
    """Matrices taking every frame's pixels onto frame k's, from points on the stands and the court."""
    small = [cv2.cvtColor(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for f in frames_]
    p0 = cv2.goodFeaturesToTrack(small[k], 1500, .01, 12)
    out = []
    for i, s in enumerate(small):
        if i == k: out.append(np.eye(3)); continue
        q, ok, _ = cv2.calcOpticalFlowPyrLK(small[k], s, p0, None, winSize=(21, 21), maxLevel=4)
        ok = ok[:, 0] == 1
        M, _ = cv2.findHomography(q[ok], p0[ok], cv2.RANSAC, 1.0)
        out.append(np.diag([2, 2, 1.]) @ M @ np.diag([.5, .5, 1]))
    return out


def ball(frames_, Gs, i, guess, half=40):
    """The ball in frame i near guess (frame i's pixels): bright, new, small. Returns its middle in frame i's pixels, or None."""
    h, w = frames_[i].shape[:2]
    x0, y0 = int(guess[0]) - half, int(guess[1]) - half
    if x0 < 0 or y0 < 0 or x0 + 2 * half > w or y0 + 2 * half > h: return None
    here = frames_[i][y0:y0 + 2 * half, x0:x0 + 2 * half].astype(np.float32)
    olds = []
    for j in (i - 5, i + 5):
        if 0 <= j < len(frames_):
            M = np.linalg.inv(Gs[i]) @ Gs[j]                          # frame j to frame i
            T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.]]) @ M
            olds.append(cv2.warpPerspective(frames_[j], T, (2 * half, 2 * half), flags=cv2.INTER_LINEAR).astype(np.float32))
    new = np.min([np.abs(here - o).sum(2) for o in olds], 0)
    light = here.mean(2)                                              # the ball is lighter than the court; its shadow, which also moves, is darker
    m = ((new > 60) & (light > np.median(light) + 25)).astype(np.uint8)
    n, lab, st, ce = cv2.connectedComponentsWithStats(m, None, 8)
    best = None
    for j in range(1, n):
        a = st[j, 4]
        if 6 <= a <= 400:
            d = np.hypot(ce[j][0] - half, ce[j][1] - half)
            if best is None or d - a * .05 < best[0]: best = (d - a * .05, j)
    if best is None: return None
    ys, xs = np.nonzero(lab == best[1]); wt = new[ys, xs]
    return np.array([x0 + (xs * wt).sum() / wt.sum(), y0 + (ys * wt).sum() / wt.sum()])


def main():
    rounds = json.load(open(f"{HERE}/rounds.json"))
    os.makedirs(f"{HERE}/work", exist_ok=True)
    only = sys.argv[1:]
    for r in rounds:
        if only and r["key"] not in only: continue
        f = r["frame"]
        fr, ts = frames(f"{HERE}/src/{r['key']}.webm", f - BEFORE, f + AFTER)
        k = BEFORE
        H, fitq = refine(from_corners(r["corners"]), fr[k])
        Gs = register(fr, k)
        guess = np.array(r.get("ball") or warp(H, np.array([[0, 0]]))[0])
        seen = {}
        # walk out from the bounce frame both ways, predicting from the last two finds
        start = ball(fr, Gs, k, guess, 80)
        if start is None: print(r["key"], "no ball at the bounce frame"); continue
        seen[k] = warp(Gs[k], start[None])[0]
        for way in (-1, 1):
            last = [seen[k]]
            for i in range(k + way, (-1 if way < 0 else len(fr)), way):
                p = 2 * last[-1] - last[-2] if len(last) > 1 else last[-1]
                q = warp(np.linalg.inv(Gs[i]), p[None])[0]
                b = ball(fr, Gs, i, q, 30 if len(last) > 1 else 60)
                if b is None: break
                last.append(warp(Gs[i], b[None])[0]); seen[i] = last[-1]
        idx = sorted(seen)
        json.dump(dict(key=r["key"], w=fr[k].shape[1], h=fr[k].shape[0], H=(H / H[2, 2]).ravel().tolist(), court=fitq, bounce_frame=f,
                       t0=ts[k], frames=[f - BEFORE + i for i in idx], t=[ts[i] for i in idx], uv=[seen[i].round(2).tolist() for i in idx]),
                  open(f"{HERE}/work/{r['key']}.json", "w"))
        for j in range(-3, 4): cv2.imwrite(f"{HERE}/work/{r['key']}_f{j}.png", fr[k + j])   # the frames around contact, untouched
        # a sheet to look at: the lines as fitted, every find, on the bounce frame
        img = fr[k].copy()
        for x0, y0, x1, y1, _ in LINES:
            p = warp(H, np.array([[x0 + (x1 - x0) * t, y0 + (y1 - y0) * t] for t in np.linspace(0, 1, 60)]))
            cv2.polylines(img, [p.astype(np.int32)], False, (0, 0, 255), 2)
        for i in idx: cv2.circle(img, tuple(int(v) for v in seen[i]), 2, (0, 255, 255) if i < k else (255, 0, 255), -1)
        c = seen[k].astype(int); crop = img[max(0, c[1] - 200):c[1] + 200, max(0, c[0] - 300):c[0] + 300]
        cv2.imwrite(f"{HERE}/work/{r['key']}_look.png", cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))
        cv2.imwrite(f"{HERE}/work/{r['key']}_all.jpg", cv2.resize(img, (1920, 1080), interpolation=cv2.INTER_AREA))
        print(r["key"], "court", fitq, "ball in", len(idx), "frames", idx[0] - k, "to", idx[-1] - k, flush=True)


if __name__ == "__main__":
    main()
