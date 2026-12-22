"""Cameras, sunlight and what a ball looks like through them.

World: x along the tape, y across it, z up, in meters. A camera is [log focal length, rotation vector, translation].
Balls are lit by one far sun, so a ball's shadow is where a cylinder along the sunlight meets the ground.
"""
import cv2
import numpy as np


def camera(p, size):
    f = np.exp(p[0])
    K = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1.0]])
    return K, cv2.Rodrigues(p[1:4])[0], p[4:7]


def project(p, size, X):
    K, R, t = camera(p, size)
    c = X @ R.T + t
    return c[:, :2] / c[:, 2:] * K[0, 0] + K[:2, 2]


def to_ground(p, size, uv, z=0.0):
    """Pixels to the level plane at height z."""
    K, R, t = camera(p, size)
    d = np.c_[(uv - K[:2, 2]) / K[0, 0], np.ones(len(uv))] @ R
    C = -R.T @ t
    return C + d * ((z - C[2]) / d[:, 2])[:, None]


def sun_direction(a):
    v = np.array([a[0], a[1], -1.0])
    return v / np.linalg.norm(v)


def ball_error(p, size, P, R, pts):
    """Pixels between outline points and the outline of a ball of radius R at P."""
    K, Rm, t = camera(p, size)
    d = np.c_[(pts - K[:2, 2]) / K[0, 0], np.ones(len(pts))]
    d /= np.linalg.norm(d, axis=1)[:, None]
    c = Rm @ P + t
    return (np.linalg.norm(np.cross(c, d), axis=1) - R) * K[0, 0] / c[2]


def shadow_error(p, size, P, R, sun, pts):
    """The same for the ball's shadow on the ground."""
    X = to_ground(p, size, pts)
    K, Rm, t = camera(p, size)
    away = np.linalg.norm(np.cross(X - P, sun), axis=1) - R
    return away * K[0, 0] / (Rm @ P + t)[2] * .6  # the ground is seen at a slant; an average scale is enough for weighting


def outlines(p, size, P, sun, R):
    """Where the ball and its shadow should appear: centre and radius, centre and 2x2 axes."""
    K, Rm, t = camera(p, size)
    r = R * K[0, 0] / (Rm @ P + t)[2]
    g = P - sun * (P[2] / sun[2])
    h = np.array([sun[0], sun[1], 0])
    h /= np.linalg.norm(h)
    side = np.array([-h[1], h[0], 0])
    e = project(p, size, np.array([P, g, g + h * R / abs(sun[2]), g + side * R]))
    return e[0], r, e[1], (e[2:] - e[1]).T


def inside(pts, c, A, s):
    return np.linalg.norm(np.linalg.solve(A, (pts - c).T), axis=0) < s


# --- the bounce ------------------------------------------------------------------------------------------------------
def path(b, t, R, G, T):
    """Ball centre at time t. b: contact time, contact x and y, velocity in, velocity out. On the ground for T."""
    t = np.atleast_1d(np.asarray(t, float))[:, None]
    vi, vo, g = b[3:6], b[6:9], np.array([0, 0, -G])
    p1 = np.array([b[1], b[2], R])
    p2 = p1 + (vi + vo) * [1, 1, 0] * T / 2
    a, c = t - b[0], t - b[0] - T
    return np.where(a < 0, p1 + vi * a + g * a * a / 2, np.where(c > 0, p2 + vo * c + g * c * c / 2, p1 + (p2 - p1) * np.clip(a / T, 0, 1)))


def patch_radius(speed_down, T, R):
    """How wide the flattened part of the ball gets. The ball is a spring: half a swing of length T, so it squashes
    by speed * T / pi, and a sphere pressed that far touches along a circle of this radius."""
    squash = min(abs(speed_down) * T / np.pi, .02)
    return np.sqrt(2 * R * squash - squash ** 2)
