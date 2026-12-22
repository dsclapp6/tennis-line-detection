"""First camera solve, from things that hold still: the tape's edges, its evenly spaced slots and balls lying on the clay.

    python pipeline/calibrate.py

One known length sets the scale: the singles and doubles sidelines are 1.370 m apart. Tape width, slot spacing and the
size of the balls are left free, which gives an outside check: a tennis ball should come out near 66 mm.
"""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.optimize import least_squares

from footage import FILMS, WORK
from geometry import ball_error, project, shadow_error, sun_direction, to_ground

LINES_APART = 1.370


# --- measuring the still pictures ------------------------------------------------------------------------------------
def tape_edges(B, p, q, half, step=6):
    """Both edges of a tape near the line p-q: where brightness is half way between tape and clay."""
    p, q = np.float64(p), np.float64(q)
    for _ in range(4):
        L = np.linalg.norm(q - p)
        u = (q - p) / L
        n = np.array([-u[1], u[0]])
        s, o = np.arange(0, L, step), np.arange(-half, half + .1, .5)
        X = p + s[:, None, None] * u + o[None, :, None] * n
        prof = map_coordinates(B, [X[..., 1], X[..., 0]], order=1, mode="nearest")
        prof = gaussian_filter1d(gaussian_filter1d(prof, 2.5, axis=0), 1.5, axis=1)  # along the tape too, to hide the slots
        E, c, w = [], len(o) // 2, int(half * .9)
        for i, r in enumerate(prof):
            hi, lo1, lo2 = np.percentile(r[c - w:c + w], 92), np.median(r[:c // 3]), np.median(r[-c // 3:])
            if hi - max(lo1, lo2) < 25:
                continue
            t1, t2 = (hi + lo1) / 2, (hi + lo2) / 2
            a, b = np.where((r > t1) & (abs(o) < half * .75))[0], np.where((r > t2) & (abs(o) < half * .75))[0]
            if not len(a) or not len(b) or a[0] == 0 or b[-1] == len(o) - 1:
                continue
            j, k = a[0], b[-1]
            E.append((s[i], o[j] - .5 * (r[j] - t1) / (r[j] - r[j - 1]), o[k] + .5 * (r[k] - t2) / (r[k] - r[k + 1])))
        E = np.array(E)
        m = (E[:, 1] + E[:, 2]) / 2
        c = np.polyfit(E[:, 0], m, 1)
        for _ in range(5):
            g = np.abs(m - np.polyval(c, E[:, 0])) < 3
            c = np.polyfit(E[g, 0], m[g], 1)
        p, q = p + np.polyval(c, 0) * n, q + np.polyval(c, L) * n
    u = (q - p) / np.linalg.norm(q - p)
    n = np.array([-u[1], u[0]])
    out = []
    for col in (1, 2):
        c = np.polyfit(E[:, 0], E[:, col], 2)
        for _ in range(8):
            r = E[:, col] - np.polyval(c, E[:, 0])
            g = np.abs(r) < max(1.2, 2.5 * np.median(np.abs(r)))
            c = np.polyfit(E[g, 0], E[g, col], 2)
        out.append(p + E[g, :1] * u + E[g, col:col + 1] * n)
    return p, q, out


def slot_centres(B, p, q):
    """The dark slots along the middle of the tape, to a fraction of a pixel."""
    L = np.linalg.norm(q - p)
    u = (q - p) / L
    n = np.array([-u[1], u[0]])
    X = p + np.arange(0, L, .5)[:, None] * u
    v = np.mean([map_coordinates(B, (X + d * n).T[::-1], order=1) for d in (-1, 0, 1)], 0)
    v = gaussian_filter1d(v, 2)
    v -= gaussian_filter1d(v, 40)
    i = np.where((v[1:-1] < v[:-2]) & (v[1:-1] <= v[2:]) & (v[1:-1] < -4))[0] + 1
    i = i[(i > 2) & (i < len(v) - 3)]
    i = i + .5 * (v[i - 1] - v[i + 1]) / (v[i - 1] - 2 * v[i] + v[i + 1])
    return p + i[:, None] * .5 * u


def number_slots(sp):
    """Count the slots. A new count starts wherever the spacing jumps (a tape joint or a missed slot)."""
    g = np.linalg.norm(np.diff(sp, axis=0), axis=1)
    r = g / [np.median(g[max(0, i - 6):i + 7]) for i in range(len(g))]
    idx, run = [0], [0]
    for q in r:
        n = round(q)
        ok = 1 <= n < 4 and abs(q - n) < .17 * n
        idx.append(idx[-1] + n if ok else 0)
        run.append(run[-1] if ok else run[-1] + 1)
    idx, run = np.array(idx, float), np.array(run)
    keep = np.array([np.sum(run == k) >= 8 for k in run])
    return sp[keep], idx[keep], np.unique(run[keep], return_inverse=True)[1]


def rim(im, c, r, n=180):
    """Outline of a resting ball: coming in from outside, where the colour is half way from clay to ball."""
    a = np.arange(n) / n * 2 * np.pi
    o = np.arange(1.22 * r, .7 * r, -.5)
    X, Y = c[0] + np.cos(a)[:, None] * o, c[1] + np.sin(a)[:, None] * o
    v = np.stack([gaussian_filter1d(map_coordinates(im[..., k], [Y, X], order=1, mode="nearest"), 2, axis=1) for k in range(3)], -1)
    D = np.linalg.norm(v - np.median(v[:, :max(6, int(.16 * r))], 1, keepdims=True), axis=2)
    span, P = max(8, int(.32 * r)), []
    for i in range(n):
        k = np.where(D[i] > 28)[0]
        if not len(k) or k[0] < 4:
            continue
        top = D[i, k[0]:k[0] + span].max()
        q = k[0] + np.argmax(D[i, k[0]:] > top / 2)
        if D[i, q] < top / 2:
            continue
        while q > 1 and D[i, q - 1] > top / 2:
            q -= 1
        t = o[q - 1] - .5 * (top / 2 - D[i, q - 1]) / (D[i, q] - D[i, q - 1])
        P.append((c[0] + np.cos(a[i]) * t, c[1] + np.sin(a[i]) * t))
    return np.array(P)


def circle(P, tol, tries=500):
    """Best circle through most of the points."""
    rng = np.random.default_rng(0)

    def through(q):
        s = np.linalg.lstsq(np.c_[2 * q, np.ones(len(q))], (q ** 2).sum(1), rcond=None)[0]
        R = np.sqrt(max(0, s[2] + s[0] ** 2 + s[1] ** 2))
        return s[:2], R, abs(np.hypot(*(P - s[:2]).T) - R) < tol
    best = max((through(P[rng.choice(len(P), 3, False)]) for _ in range(tries)), key=lambda s: s[2].sum())
    for _ in range(5):
        best = through(P[best[2]])
    return best


def resting_ball(im, x, y, r):
    """Outline of a ball lying still, and of its shadow."""
    c = np.array([x, y], float)
    for _ in range(3):
        P = rim(im, c, r)
        c, r, ok = circle(P, max(1., .035 * r))
    lum = cv2.GaussianBlur(im, (0, 0), 1).sum(-1)
    y0, y1 = int(c[1] - .2 * r), int(min(c[1] + 2.6 * r, im.shape[0] - 3))
    x0, x1 = int(max(c[0] - 1.8 * r, 0)), int(min(c[0] + 2.6 * r, im.shape[1] - 3))
    sub = lum[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    dark = (sub < (np.median(sub[sub > 150]) + 50) / 2) & (np.hypot(xx - c[0], yy - c[1]) >= r * 1.05)
    dark = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5)))
    _, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    blob = (lab == 1 + st[1:, 4].argmax()).astype(np.uint8)
    s = max(cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=len)[:, 0] + [x0, y0]
    h, w = im.shape[:2]
    s = s[(np.hypot(*(s - c).T) > r * 1.12) & (s[:, 0] > x0 + 2) & (s[:, 1] > y0 + 2) & (s[:, 0] < min(x1 - 3, w - 8)) & (s[:, 1] < min(y1 - 3, h - 8))]
    return P[ok], s[::3].astype(float)


# --- the solve -------------------------------------------------------------------------------------------------------
class Scene:
    """What the still pictures show, and which entries of the unknowns q belong to what.

    q = tape width, slot spacing, ball radius, then per film: camera, sun, slot offsets, resting ball positions.
    """

    def __init__(self):
        self.films, self.at, i = [], {}, 3
        for film, f in FILMS.items():
            blue = cv2.imread(str(WORK / film / "clean.png"))[..., 0].astype(np.float32)
            late = cv2.imread(str(WORK / film / "late.png")).astype(np.float32)
            X = np.load(WORK / film / "ground.npz")["clean"]
            move = lambda p: cv2.perspectiveTransform(p[None], X)[0]
            L, at = {}, {}
            for side in ("near", "far"):
                p, q, (a, b) = tape_edges(blue, *f["lines"][f[side]], half=85 if side == "near" else 45)
                sp, idx, run = number_slots(slot_centres(blue, p, q))
                L[side] = move(a)[::3], move(b)[::3], move(sp), idx, run
            balls = [resting_ball(late, *b) for b in f["resting"]]
            for name, n in (("cam", 7), ("sun", 2), ("near", L["near"][4].max() + 1), ("far", L["far"][4].max() + 1), ("balls", 2 * len(balls))):
                at[name] = slice(i, i + n)
                i += n
            self.films.append((film, f["size"], L, balls))
            self.at[film] = at
        self.n = i

    def error(self, q, parts=False):
        """Every measured point against where q says it should be, in pixels (weighted)."""
        out = []
        for film, size, L, balls in self.films:
            at = self.at[film]
            p, sun = q[at["cam"]], sun_direction(q[at["sun"]])
            for side, y0 in (("near", 0), ("far", LINES_APART)):
                a, b, sp, idx, run = L[side]
                for pts, y in ((a, y0), (b, y0 + q[0])):
                    X = to_ground(p, size, pts)
                    Y = X.copy()
                    Y[:, 1] = y
                    out.append((f"{film} {side} edge", np.linalg.norm(project(p, size, Y) - pts, axis=1) * np.sign(X[:, 1] - y) / 1.5))
                X = np.c_[q[at[side]][run] + q[1] * idx, np.full(len(idx), y0 + q[0] / 2), np.zeros(len(idx))]
                out.append((f"{film} {side} slots", (project(p, size, X) - sp).ravel()))
            for j, (rimpts, shade) in enumerate(balls):
                P = np.r_[q[at["balls"]][2 * j:2 * j + 2], q[2]]
                out.append((f"{film} ball {j}", ball_error(p, size, P, q[2], rimpts) / 2))
                out.append((f"{film} shadow {j}", shadow_error(p, size, P, q[2], sun, shade) / 2))
        out = [(n, np.clip(np.nan_to_num(v, nan=99), -300, 300)) for n, v in out]
        return out if parts else np.concatenate([v for _, v in out])

    def start(self, flip, focal):
        """A rough first guess from the four ends of the two tapes."""
        q = np.zeros(self.n)
        q[:3] = flip * .045, .02, .033
        for (film, size, L, balls), f0 in zip(self.films, focal):
            at, best = self.at[film], None
            ends = np.array([L["near"][0][0], L["near"][0][-1], L["far"][0][0], L["far"][0][-1]])
            K = np.array([[f0 * 4096, 0, size[0] / 2], [0, f0 * 4096, size[1] / 2], [0, 0, 1.]])
            for d in (1, -1):
                for long in (1.2, 1.8, 2.6):
                    for x0 in (-1.5, -.7, 0, .7, 1.5):
                        o = np.array([[0, 0, 0], [d * long, 0, 0], [x0, LINES_APART, 0], [x0 + d * long, LINES_APART, 0]], float)
                        ok, rv, tv = cv2.solvePnP(o, ends, K, None)
                        if not ok or (-cv2.Rodrigues(rv)[0].T @ tv)[2, 0] < .1:
                            continue
                        p = np.r_[np.log(f0 * 4096), rv.ravel(), tv.ravel()]
                        e = np.linalg.norm(project(p, size, o) - ends)
                        if best is None or e < best[0]:
                            best = e, p
            if best is None:
                return None
            p = q[at["cam"]] = best[1]
            for side in ("near", "far"):
                _, _, sp, idx, run = L[side]
                X = to_ground(p, size, sp)
                q[at[side]] = [np.median((X[:, 0] - .02 * idx)[run == j]) for j in range(run.max() + 1)]
            at_rest = [to_ground(p, size, b.mean(0)[None], .033)[0, :2] for b, _ in balls]
            q[at["balls"]] = np.ravel(at_rest)
            q[at["sun"]] = (to_ground(p, size, balls[0][1]).mean(0)[:2] - at_rest[0]) / .033
        return q


def main():
    s, best = Scene(), None
    for fa in (.8, 1.4, 2.2):
        for fb in (.8, 1.4, 2.2):
            for flip in (1, -1):
                q = s.start(flip, (fa, fb))
                if q is None:
                    continue
                r = least_squares(s.error, q, loss="soft_l1", x_scale="jac", max_nfev=120)
                if best is None or r.cost < best.cost:
                    best = r
    r = least_squares(s.error, best.x, loss="soft_l1", x_scale="jac", max_nfev=600)
    sd = np.sqrt(np.diag(np.linalg.pinv(r.jac.T @ r.jac)) * 2 * r.cost / (len(r.fun) - len(r.x)))
    print(f"tape {abs(r.x[0]) * 1e3:.1f} mm wide, slots every {r.x[1] * 1e3:.2f} mm, balls {r.x[2] * 2e3:.1f} +- {sd[2] * 2e3:.1f} mm across")
    np.save(WORK / "still.npy", r.x)


if __name__ == "__main__":
    main()
