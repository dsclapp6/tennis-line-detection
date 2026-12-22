"""Finds the mark each bounce left in the clay, compares it with results.json, and sets the error of the landing spot.

    python pipeline/clay.py            writes clay.json

The clay settles within about ten frames. The court averaged over the frames before the bounce, against the same
averaged well after it, shows what stayed changed. bounces.json lists frames in which nothing covers the spot. A lasting
mark lies flat, so unlike flying dust it can be measured from one camera. The fitted flight only says which patch of
ground to look at.
"""
import json
import warnings

import cv2
import numpy as np
from scipy.stats import t as student

from bounce import cam, ground
from footage import BOUNCES, FILMS, ROOT, WORK, frame
from geometry import project

STEP, REACH = .6, 130           # mm per pixel, and mm shown on each side of the fitted contact


def from_above(cams, film, n, x, y, step=STEP, reach=REACH):
    """The ground around (x, y) in frame n as if seen from straight above."""
    g = np.arange(-reach, reach, step) / 1e3
    gx, gy = np.meshgrid(x + g, y - g)
    uv = project(cam(cams[film], film, n), FILMS[film]["size"], np.c_[gx.ravel(), gy.ravel(), 0 * gx.ravel()])
    uv = uv.reshape(*gx.shape, 2).astype(np.float32)
    return cv2.remap(frame(film, n), uv[..., 0], uv[..., 1], cv2.INTER_LINEAR)


def views(cams, name, x, y, **k):
    """Every frame before the bounce, and every frame after it, from above."""
    b = BOUNCES[name]
    before, after = [[from_above(cams, b["film"], n, x, y, **k) for n in range(r[0], r[1] + 1) if str(n) in ground(b["film"])]
                     for r in (b["before"], b["after"])]
    if b.get("shadowed"):                       # a shadow passes over the spot: leave out whatever it covers
        lit = np.median(before, 0).sum(-1) / 2
        for i, im in enumerate(after):
            dark = cv2.dilate((im.sum(-1) < lit).astype(np.uint8), np.ones((9, 9))) > 0
            after[i] = np.where(dark[..., None], np.nan, im)
    return before, after


def middle(pictures):
    """Median picture, without the pixels that were left out."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")         # pixels left out of every picture
        return np.nan_to_num(np.nanmedian(pictures, 0))


def before_after(cams, name, x, y, **k):
    return [middle(v) for v in views(cams, name, x, y, **k)]


def lasting(a, b):
    """Change from a to b. What is the same all along the line (light, a hair of misalignment at the tape) is taken off."""
    outside = cv2.dilate(((a.sum(-1) == 0) | (b.sum(-1) == 0)).astype(np.uint8), np.ones((25, 25))) > 0
    d = np.where(outside[..., None], np.nan, b - a)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")         # rows that lie wholly outside the picture
        d -= np.nanmedian(d, 1, keepdims=True)
    return cv2.GaussianBlur(np.nan_to_num(d), (0, 0), 1.5)


def find(change, dx=0, dy=0, limit=4):
    """The strongest connected patch of change near the middle, or near (dx, dy): its energy-weighted centre and its extent, in mm,
    and how much stronger it is than anything else nearby."""
    e = cv2.GaussianBlur(np.linalg.norm(change, axis=2), (0, 0), 4)
    g = np.arange(e.shape[0]) * STEP - REACH
    x, y = np.meshgrid(g, -g)
    far = np.hypot(x - dx, y - dy)
    ring = e[(far > 75) & (far < 110)]
    calm = np.median(ring)
    hot = (e > calm + limit * 1.48 * np.median(abs(ring - calm))) & (far < 60)
    n, lab = cv2.connectedComponents(hot.astype(np.uint8))
    if n < 2:
        return None
    blob = lab == max(range(1, n), key=lambda i: e[lab == i].sum())
    w = (e - calm) * blob
    other = max([e[lab == i].max() for i in range(1, n) if (lab == i).sum() and not blob[lab == i].any()] + [ring.max()])
    return (w * x).sum() / w.sum(), (w * y).sum() / w.sum(), y[blob].min(), y[blob].max(), (e[blob].max() - calm) / (other - calm)


def repeat_error(before, after, change, y):
    """How far the middle of the mark moves when it is measured again: from half the frames, with the search moved
    15 mm each way, and with stricter limits. It never looks at how far the mark is from the fit."""
    half = lambda v: (middle(v[:len(v) // 2]), middle(v[len(v) // 2:]))
    sets = [[find(lasting(a, b)) for a in half(before) for b in half(after)],
            [find(change, dx, dy) for dx, dy in ((15, 0), (-15, 0), (0, 15), (0, -15))],
            [find(change, limit=k) for k in (6, 8)]]
    return float(np.sqrt(sum(np.mean([(m[1] - y) ** 2 for m in s if m]) for s in sets if any(s))))


def verdict(gap, error):
    """One rule for every ball. error is the 95% range; half of it is about one standard error."""
    if abs(gap) <= error / 2:
        return "close"
    return ("probably " if abs(gap) <= error else "") + ("touched" if gap < 0 else "missed")


def main():
    r = json.loads((ROOT / "results.json").read_text())
    cams, marks = {f: np.array(c) for f, c in r["cameras"].items()}, {}
    for name, v in r["bounces"].items():
        before, after = views(cams, name, *v["contact"])
        d = lasting(middle(before), middle(after))
        np.save(WORK / f"change_{name}.npy", d)
        m = find(d)
        if m is None:
            print(f"{name}: no mark to measure")
            continue
        marks[name] = dict(mark_minus_fit_mm=round(float(m[1]), 1), repeat_mm=round(repeat_error(before, after, d, m[1]), 1),
                           along_mm=round(float(m[0]), 1), from_mm=round(float(m[2])), to_mm=round(float(m[3])), stands_out=round(float(m[4]), 1))
        print(name, marks[name], flush=True)
    # Ball J was added once the size of the error was known, so it plays no part in setting it.
    first = [v for n, v in marks.items() if not BOUNCES[n].get("added_later")]
    rms = lambda k: float(np.sqrt(np.mean([v[k] ** 2 for v in first])))
    # The marks' own error is about as large as the differences, so taking it off would leave next to nothing. It is
    # left in: the fit gets the blame for all of it. Rounded up to a whole millimetre.
    error = int(np.ceil(student.ppf(.975, len(first)) * rms("mark_minus_fit_mm")))
    out = dict(difference_rms_mm=round(rms("mark_minus_fit_mm"), 1), mark_repeat_rms_mm=round(rms("repeat_mm"), 1), landing_error_mm=error,
               marks=marks, verdicts={n: verdict(v["gap_mm"], error) for n, v in r["bounces"].items()})
    (ROOT / "clay.json").write_text(json.dumps(out, indent=1))
    print({k: v for k, v in out.items() if k != "marks"})


if __name__ == "__main__":
    main()
