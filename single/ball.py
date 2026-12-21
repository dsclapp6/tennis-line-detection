"""Ball candidates in a single-camera video: small things that are brighter than the same spot just before and just after."""
import numpy as np, cv2

def candidates(prev, cur, nxt, top=12):
    """Rows of (x, y, strength, length, width, angle) in pixels. Pictures are 8-bit colour, about 720 lines high."""
    a, b, c = (cv2.GaussianBlur(i, (0, 0), .8).astype(np.int16) for i in (prev, cur, nxt))
    d = np.clip(np.minimum(b - a, b - c), 0, 255)              # brighter than before AND than after
    d = (d[..., 1] + d[..., 2] + d[..., 0] // 2).astype(np.float32) / 2.5     # yellow-green ball: blue counts half
    s = cv2.GaussianBlur(d, (0, 0), 1.6)
    peak = (s == cv2.dilate(s, np.ones((11, 11), np.uint8))) & (s > 3)
    y, x = np.nonzero(peak); v = s[y, x]
    H, W = d.shape; H4, W4 = H // 4, W // 4                    # brightness around it, at quarter size to save time
    far = cv2.GaussianBlur(cv2.resize(d[:4 * H4, :4 * W4], (W4, H4), interpolation=cv2.INTER_AREA), (0, 0), 2.25)
    ring = far[np.minimum(y // 4, H4 - 1), np.minimum(x // 4, W4 - 1)]   # a ball is alone; a moving player is not
    o = np.argsort(-(v - 2.5 * ring))[:2 * top]
    out = []
    for i in o:
        X, Y = x[i], y[i]; r = 12
        y0, x0 = max(0, Y - r), max(0, X - r); p = d[y0:Y + r + 1, x0:X + r + 1]
        m = (p > .4 * d[max(0,Y-1):Y + 2, max(0,X-1):X + 2].max()).astype(np.uint8)
        n, lab, st, ce = cv2.connectedComponentsWithStats(m, connectivity=8)
        k = lab[Y - y0, X - x0]
        if k == 0: out.append((X, Y, v[i] - 2.5 * ring[i], 1, 1, 0)); continue
        yy, xx = np.nonzero(lab == k); w = p[yy, xx]
        mx, my = (xx * w).sum() / w.sum(), (yy * w).sum() / w.sum()
        C = np.cov(np.vstack([xx, yy]), aweights=w) if len(w) > 2 else np.eye(2) * .1
        e, V = np.linalg.eigh(C)
        out.append((x0 + mx, y0 + my, v[i] - 2.5 * ring[i], np.sqrt(12 * max(e[1], .08)), np.sqrt(12 * max(e[0], .08)), np.arctan2(V[1, 1], V[0, 1])))
    out = np.array(out, float).reshape(-1, 6)
    return out[(out[:, 4] < 8) & (out[:, 3] < 45)]                            # a ball or its streak: thin, not huge


def distinct(frames):
    """Indices of frames that differ from the one before: converted videos repeat frames."""
    step = np.array([cv2.absdiff(a[::4, ::4], b[::4, ::4]).mean() for a, b in zip(frames, frames[1:])])
    return [0] + [i + 1 for i in np.nonzero(step > .5 * np.median(step))[0]]
