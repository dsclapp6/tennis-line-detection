"""Follows each ball in 3D from its outline and its shadow, and measures how far it landed from the tape.

    python pipeline/bounce.py          writes results.json

A ball and its shadow in one picture pin it down in space: the camera gives one direction, the sunlight another. All
flights, both cameras, the sun, the tape and the size of the balls are solved together. The clay is never looked at
here; clay.py does that afterwards.
"""
import functools
import json

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.optimize import least_squares

from calibrate import LINES_APART, Scene
from footage import BOUNCES, FILMS, REAL_FPS, ROOT, WORK, frame
from geometry import ball_error, camera, inside, outlines, patch_radius, path, project, shadow_error, sun_direction, to_ground

G = 9.81 / REAL_FPS ** 2
CONTACT = .0045 * REAL_FPS          # frames on the ground; 4 to 5 ms is typical for a tennis ball
SPAN = 5                            # frames used on each side of the bounce
KERNEL = np.sqrt(8)                 # neighbouring outline points share noise, so they count for less


@functools.cache
def ground(film):
    z = np.load(WORK / film / "ground.npz")
    return {k: z[k] for k in z.files}


@functools.cache
def clean(film):
    return cv2.imread(str(WORK / film / "clean.png"))


@functools.lru_cache(400)
def window(film, n, x0, y0, x1, y1):
    """Part of one frame, and of the same view without balls, both slightly smoothed. (Whole 4K frames would fill the memory.)"""
    M = np.linalg.inv(ground(film)[str(n)]) @ ground(film)["clean"]
    shift = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.]])
    empty = cv2.warpPerspective(clean(film), shift @ M, (x1 - x0, y1 - y0))
    return [cv2.GaussianBlur(im, (0, 0), 1).astype(np.float32) for im in (frame(film, n)[y0:y1, x0:x1], empty)]


class Cameras:
    """The camera of any frame: same lens as the still pictures, moved so the ground lands where the frame shows it."""
    known = {}

    def __call__(self, still, film, n):
        size = FILMS[film]["size"]
        gx, gy = np.meshgrid(np.linspace(.1, .9, 5) * size[0], np.linspace(.45, .95, 5) * size[1])
        g = np.c_[gx.ravel(), gy.ravel()]
        if (film, n) not in self.known:
            seen = cv2.perspectiveTransform(g[None], np.linalg.inv(ground(film)[str(n)]))[0]
            self.known[film, n] = seen, still.copy()
        seen, p = self.known[film, n]
        X, p = to_ground(still, size, g), p.copy()
        p[0] = still[0]
        for _ in range(5):
            a, J = project(p, size, X), np.empty((seen.size, 6))
            for j in range(6):
                d = p.copy()
                d[1 + j] += 1e-6
                J[:, j] = ((project(d, size, X) - a) / 1e-6).ravel()
            s = np.linalg.lstsq(J, (seen - a).ravel(), rcond=None)[0]
            p[1:] += s
            if abs(s).max() < 1e-9:
                break
        return p


cam = Cameras()


def edge(I, B, c, axes, shadow, n=120):
    """Outline of a moving ball or shadow. Coming in from outside, it is where the change from the empty court reaches
    half way: such a point was covered for half the exposure, so together they outline the middle of the exposure."""
    a = np.arange(n) / n * 2 * np.pi
    s = np.arange(1.75, .3, -.5 / np.linalg.norm(axes, axis=0).mean())
    U = (axes @ np.c_[np.cos(a), np.sin(a)].T).T
    X = c + U[:, None] * s[None, :, None]
    i, b = (np.stack([map_coordinates(A[..., k], [X[..., 1], X[..., 0]], order=1, mode="nearest") for k in range(3)], -1) for A in (I, B))
    m = np.clip(1 - i.sum(-1) / np.maximum(b.sum(-1), 30), 0, 1) if shadow else np.linalg.norm(i - b, axis=2)
    m, step, P = gaussian_filter1d(m, 2, axis=1), s[0] - s[1], []
    for j, r in enumerate(m):
        k = np.where(r > (.2 if shadow else 26))[0]
        if not len(k) or k[0] < 3 or (shadow and r[k[0]:k[0] + int(.6 / step)].max() < .72):
            continue
        half = .87 / 2 if shadow else r[k[0]:k[0] + int(.45 / step)].max() / 2
        t = np.argmax(r > half)
        if t:
            P.append(c + U[j] * (s[t - 1] - step * (half - r[t - 1]) / (r[t] - r[t - 1])))
    return np.array(P).reshape(-1, 2)


class World:
    def __init__(self, names=None):
        self.scene = Scene()
        self.names = list(names or BOUNCES)
        self.still = np.load(WORK / "still.npy")
        self.q, self.flights, self.seen = self.still.copy(), {}, {}

    def of(self, q, name):
        film = BOUNCES[name]["film"]
        at = self.scene.at[film]
        return film, FILMS[film]["size"], q[at["cam"]], sun_direction(q[at["sun"]]), q[2]

    def ball(self, b, n, R):
        return path(b, n, R, G, CONTACT)[0]

    def seed(self, name):
        """First flight from bounces.json, which says which ball is meant: ball and shadow, clicked in four frames."""
        film, size, still, sun, R = self.of(self.q, name)
        N, P = [], []
        for n, v in BOUNCES[name]["seeds"].items():
            p, v = cam(still, film, int(n)), np.array(v, float)
            f = lambda x: np.r_[project(p, size, x[None])[0] - v[:2], project(p, size, (x - sun * (x[2] / sun[2]))[None])[0] - v[2:]]
            P.append(least_squares(f, to_ground(p, size, v[2:][None])[0] + [0, 0, .1], x_scale=.05).x)
            N.append(float(n))
        N, P, best = np.array(N), np.array(P), None
        for t in np.arange(N[1], N[2] + .01, .1):
            b = np.r_[t, P[1:3].mean(0)[:2], P[1] - P[0], P[3] - P[2]]
            s = least_squares(lambda b: ((path(b, N, R, G, CONTACT) - P) / .01).ravel(), b, x_scale="jac")
            if best is None or s.cost < best.cost:
                best = s
        return best.x

    def look(self, name, slack):
        """Outline points near where the flight says the ball and its shadow are, in every usable frame."""
        film, size, still, sun, R = self.of(self.q, name)
        b, mid, out = self.flights[name], BOUNCES[name]["frame"], {}
        for n in range(mid - SPAN, mid + SPAN + 1):
            if abs(n - (b[0] + CONTACT / 2)) < .42 or str(n) not in ground(film):
                continue  # the bounce itself: the ball moves both ways during this exposure
            P = self.ball(b, n, R)
            if not .02 < P[2] < .42:
                continue
            p = cam(still, film, n)
            u, r, c, A = outlines(p, size, P, sun, R)
            if not (4 < u[0] < size[0] - 4 and 4 < u[1] < size[1] - 4):
                continue
            E = np.eye(2) * r
            # everything within reach of either outline, on a coarse grid so that small changes reuse the same window
            reach = 1.8 * max(r, np.linalg.norm(A, axis=1).max())
            lo = np.floor((np.minimum(u, c) - reach) / 128) * 128
            hi = np.ceil((np.maximum(u, c) + reach) / 128) * 128
            lo, hi = np.clip(lo, 0, size).astype(int), np.clip(hi, 0, size).astype(int)
            I, B = window(film, n, *map(int, (*lo, *hi)))
            on = lambda x: (x > 4).all(1) & (x[:, 0] < size[0] - 5) & (x[:, 1] < size[1] - 5)
            bp, sp = edge(I, B, u - lo, E, False) + lo, edge(I, B, c - lo, A, True) + lo
            bp = bp[on(bp) & ~inside(bp, c, A, 1.12) & inside(bp, u, E, slack) & ~inside(bp, u, E, 2 - slack)]
            sp = sp[on(sp) & ~inside(sp, u, E, 1.15) & inside(sp, c, A, slack) & ~inside(sp, c, A, 2 - slack)]
            out[n] = bp, sp
        self.seen[name] = out

    def error(self, q, name, b, cams, offset=0, keep=None):
        film, size, _, sun, R = self.of(q, name)
        out = []
        for n, (bp, sp) in self.seen[name].items():
            if keep and not keep(n - self.flights[name][0]):  # not b: the choice must hold still during a fit
                continue
            P = self.ball(b, n, R)
            out.append((ball_error(cams[n], size, P, R, bp) - offset) / 3 / KERNEL)
            out.append(shadow_error(cams[n], size, P, R, sun, sp) / 2 / KERNEL)
        return np.concatenate(out)

    def cams(self, q, name):
        film, _, still, _, _ = self.of(q, name)
        return {n: cam(still, film, n) for n in self.seen[name]}

    def fit_alone(self, name, q, free_edge=False, keep=None, hold=.05):
        """One flight with everything else held. free_edge lets the seen outline of the ball sit in or out a little."""
        cams, b0 = self.cams(q, name), self.flights[name]
        scale = np.r_[1, .3, .3, [.1] * 6]
        f = lambda v: np.r_[self.error(q, name, v[:9], cams, v[9] if free_edge else 0, keep), (v[:9] - b0) / scale * hold]
        return least_squares(f, np.r_[b0, [0] * free_edge], loss="soft_l1", x_scale="jac").x[:9]

    def solve(self, rounds=8):
        """Everything at once, by damped Gauss-Newton with the outliers played down."""
        q, F, names, N0 = self.q, self.flights, self.names, self.scene.n
        soft = lambda E: sum((2 * (np.sqrt(1 + r * r) - 1)).sum() for r in E)
        every = lambda q, F, C: [self.scene.error(q) / 2] + [self.error(q, n, F[n], C[n]) for n in names]
        where = lambda q: {n: self.cams(q, n) for n in names}
        step, lam = np.maximum(np.abs(q) * 1e-5, 1e-6), 1e-3
        C = where(q)
        E = every(q, F, C)
        cost = soft(E)
        for _ in range(rounds):
            at = np.cumsum([0] + [len(r) for r in E])
            J = np.zeros((at[-1], N0 + 9 * len(names)))
            for j in range(N0):
                d = q.copy()
                d[j] += step[j]
                J[:at[1], j] = (self.scene.error(d) / 2 - E[0]) / step[j]
                for a, n in enumerate(names):
                    s = self.scene.at[BOUNCES[n]["film"]]
                    if j < 3 or any(s[k].start <= j < s[k].stop for k in ("cam", "sun")):
                        J[at[a + 1]:at[a + 2], j] = (self.error(d, n, F[n], self.cams(d, n) if j > 2 else C[n]) - E[a + 1]) / step[j]
            for a, n in enumerate(names):
                for j in range(9):
                    d = F[n].copy()
                    d[j] += 1e-6
                    J[at[a + 1]:at[a + 2], N0 + 9 * a + j] = (self.error(q, n, d, C[n]) - E[a + 1]) / 1e-6
            r = np.concatenate(E)
            w = 1 / np.sqrt(1 + r * r)
            A, g = J.T @ (J * w[:, None]), J.T @ (r * w)
            while True:
                s = -np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), g)
                q1, F1 = q + s[:N0], {n: F[n] + s[N0 + 9 * a:N0 + 9 * a + 9] for a, n in enumerate(names)}
                C1 = where(q1)
                E1 = every(q1, F1, C1)
                if soft(E1) < cost:
                    break
                lam *= 10
                if lam > 1e6:
                    return A
            gain, cost = cost - soft(E1), soft(E1)
            q, F, C, E, lam = q1, F1, C1, E1, max(lam / 10, 1e-9)
            self.q, self.flights = q, F
            if gain < 1e-3 * cost:
                break
        return A

    def run(self):
        for n in self.names:
            self.flights[n] = self.seed(n)
            for i in range(6):
                self.look(n, 1.45 if i < 3 else 1.25)
                self.flights[n] = self.fit_alone(n, self.q, hold=.5)
        for i in range(6):
            for n in self.names:
                self.look(n, 1.35 if i < 2 else 1.22)
            A = self.solve()
            print(f"round {i}: tape {abs(self.q[0]) * 1e3:.1f} mm, balls {self.q[2] * 2e3:.1f} mm", flush=True)
        self.sure = np.linalg.pinv(A)

    # --- the answer --------------------------------------------------------------------------------------------------
    def tape_at(self, q, name, x):
        """The tape's two edges right beside the bounce, as measured in the picture (the tape is not perfectly straight)."""
        film, size, still, _, _ = self.of(q, name)
        L = next(f[2] for f in self.scene.films if f[0] == film)[BOUNCES[name]["line"]]
        y = []
        for pts in L[:2]:
            X = to_ground(still, size, pts)
            y.append(np.median(X[abs(X[:, 0] - x) < .12, 1]))
        return max(y), min(y)

    def gap(self, name):
        """Distance from the flattened patch to the nearest edge of the tape; negative when they overlap."""
        def beyond(q, b):
            hi, lo = self.tape_at(q, name, b[1])
            y = b[2] + (b[4] + b[7]) * CONTACT / 4                      # middle of the slide on the ground
            return (y - hi if y > (hi + lo) / 2 else lo - y), y, (hi, lo)
        b, R = self.flights[name], self.q[2]
        centre, y, tape = beyond(self.q, b)
        patch = lambda t: patch_radius(b[5], t * REAL_FPS, R)
        # The same bounce worked out other ways. How much the answer moves is most of its uncertainty.
        ways = [dict(), dict(free_edge=True), dict(keep=lambda t: abs(t) < 3.2), dict(keep=lambda t: abs(t) > 1.6)]
        others = [beyond(q, self.fit_alone(name, q, **w))[0] - centre for q in (self.q, self.still) for w in ways]
        j = self.scene.n + 9 * self.names.index(name) + 2
        parts = dict(fit=self.sure[j, j] ** .5, other_ways=np.sqrt(np.mean(np.square(others))),
                     time_on_ground=(patch(.0055) - patch(.0035)) / 2, tape_edge=.0015)
        mm = lambda v: round(float(v) * 1e3, 1)
        return dict(film=BOUNCES[name]["film"], gap_mm=mm(centre - patch(.0045)), plus_minus_mm=mm(2 * np.sqrt(sum(v ** 2 for v in parts.values()))),
                    patch_radius_mm=mm(patch(.0045)), speed_down=round(float(-b[5] * REAL_FPS), 2),
                    contact=[float(b[1] + (b[3] + b[6]) * CONTACT / 4), float(y)], tape=[float(v) for v in tape],
                    uncertainty_mm={k: mm(v) for k, v in parts.items()}, flight=b.tolist())


def main():
    w = World()
    w.run()
    r = {n: w.gap(n) for n in w.names}
    out = dict(ball_mm=round(w.q[2] * 2e3, 1), tape_mm=round(abs(w.q[0]) * 1e3, 1), radius=w.q[2],
               cameras={f: w.q[w.scene.at[f]["cam"]].tolist() for f in FILMS}, sun={f: sun_direction(w.q[w.scene.at[f]["sun"]]).tolist() for f in FILMS}, bounces=r)
    (ROOT / "results.json").write_text(json.dumps(out, indent=1))
    for n, v in r.items():
        print(f"{n}: gap {v['gap_mm']:6.1f} +- {v['plus_minus_mm']:.1f} mm   patch radius {v['patch_radius_mm']} mm")


if __name__ == "__main__":
    main()
