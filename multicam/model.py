"""Camera model and ball physics shared by the caller, the replay and the checks.

World frame (metres): the line's OUTER edge is y = 0, in-court is +y, x runs along the line, z is up.
Stand outside the court facing in: x is to your right. A mark touching y >= 0 is IN.

Camera = dict(K9=[f, cx, cy, k1, k2, p1, p2], rvec, tvec, size=(w, h)).
"""
import numpy as np
import cv2

G = 9.81
BALL_R, BALL_M = 0.0335, 0.058
DRAG = 0.5 * 1.2 * 0.55 * np.pi * BALL_R**2 / BALL_M   # drag deceleration = DRAG * speed^2


def look_at(C, target):
    """World-to-camera R, t for a camera at C aimed at target (x right, y down, z forward)."""
    C, target = np.asarray(C, float), np.asarray(target, float)
    fwd = (target - C) / np.linalg.norm(target - C)
    right = np.cross(fwd, [0, 0, 1.0]); right /= np.linalg.norm(right)
    R = np.array([right, np.cross(fwd, right), fwd])
    return R, -R @ C


def K_dist(k):
    f, cx, cy, k1, k2, p1, p2 = k
    return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]]), np.array([k1, k2, p1, p2])


def project(k, rvec, tvec, X):
    """Nx3 world points -> Nx2 pixels, lens distortion included."""
    f, cx, cy, k1, k2, p1, p2 = k
    Xc = X @ cv2.Rodrigues(np.asarray(rvec, float))[0].T + tvec
    x, y = Xc[:, 0] / Xc[:, 2], Xc[:, 1] / Xc[:, 2]
    r2 = x * x + y * y
    s = 1 + k1 * r2 + k2 * r2 * r2
    return np.column_stack([f * (x * s + 2 * p1 * x * y + p2 * (r2 + 2 * x * x)) + cx,
                            f * (y * s + p1 * (r2 + 2 * y * y) + 2 * p2 * x * y) + cy])


def undistort(k, uv):
    """Pixels -> normalised image coordinates (as if f = 1, no distortion)."""
    K, dist = K_dist(k)
    return cv2.undistortPoints(np.asarray(uv, float).reshape(-1, 1, 2), K, dist).reshape(-1, 2)


def centre(rvec, tvec):
    return -cv2.Rodrigues(np.asarray(rvec, float))[0].T @ tvec


def triangulate(cams, uvs):
    """3D point from >= 2 views by linear least squares. Good enough to start the full fit."""
    A = []
    for c, uv in zip(cams, uvs):
        P = np.hstack([cv2.Rodrigues(np.asarray(c["rvec"]))[0], np.reshape(c["tvec"], (3, 1))])
        x, y = undistort(c["K9"], uv)[0]
        A += [x * P[2] - P[0], y * P[2] - P[1]]
    X = np.linalg.svd(np.array(A))[2][-1]
    return X[:3] / X[3]


# Ball parameters: touch x, touch y, touch time, velocity in (3), velocity out (3),
# unmodelled acceleration in (3) and out (3) (spin, mostly), contact time, ball radius.
N_BALL = 17


def ball_at(b, t):
    """Ball centre at times t: flies in, squashes for b[15] seconds, flies out."""
    t = np.atleast_1d(t)
    r, Tc = b[16], b[15]
    p1, vin, vout = np.array([b[0], b[1], r]), b[3:6], b[6:9]
    p2 = p1 + np.array([1, 1, 0]) * (vin + vout) / 2 * Tc
    grav = np.array([0, 0, -G])
    # shortcut: drag is held constant over the fit window (~0.1 s); integrate it for longer arcs
    ain = grav - DRAG * np.linalg.norm(vin) * vin + b[9:12]
    aout = grav - DRAG * np.linalg.norm(vout) * vout + b[12:15]
    a, c = (t - b[2])[:, None], (t - b[2] - Tc)[:, None]
    s = a / Tc
    mid = p1 + (p2 - p1) * s + np.array([0, 0, -1]) * -vin[2] * Tc / np.pi * np.sin(np.pi * np.clip(s, 0, 1))
    return np.where(a < 0, p1 + vin * a + ain * a * a / 2, np.where(c > 0, p2 + vout * c + aout * c * c / 2, mid))


def footprint(b, n=41):
    """Contact patch over time: centre x, y and radius. The ball rolls/skids while it is squashed, so the
    mark is a short smear, not a point. Squash depth comes from impact speed and contact time (spring model)."""
    c = ball_at(b, b[2] + np.linspace(0, b[15], n))
    squash = np.clip(b[16] - c[:, 2], 0, b[16])
    return c[:, 0], c[:, 1], np.sqrt(2 * b[16] * squash - squash**2)


def margin(b):
    """Metres by which the mark reaches past the line's outer edge. Positive = touches the line or court = IN."""
    _, y, a = footprint(b)
    return np.max(y + a)


def reach(b):
    """Mark radius where it comes closest to being in: what a wrong mark size would move the answer by."""
    _, y, a = footprint(b)
    return a[np.argmax(y + a)]
