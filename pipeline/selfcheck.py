"""Checks the measuring code against made-up bounces whose answer is known, and the saved results against the website.

    python pipeline/selfcheck.py       needs no film; takes a few seconds
"""
import json

import numpy as np
from scipy.optimize import least_squares

from bounce import CONTACT, G, KERNEL
from clay import verdict
from footage import BOUNCES, FILMS, ROOT
from geometry import ball_error, outlines, patch_radius, path, project, shadow_error, to_ground

r = json.loads((ROOT / "results.json").read_text())
site = json.loads((ROOT / "web/bounces.json").read_text())
film = "5740606"
size, p, sun, R = FILMS[film]["size"], np.array(r["cameras"][film]), np.array(r["sun"][film]), r["radius"]
rng = np.random.default_rng(1)


def check(name, value, limit):
    print(f"{'ok  ' if value < limit else 'FAIL'} {name}: {value:.3g} (limit {limit:g})")
    assert value < limit, name


X = np.c_[rng.uniform(.8, 1.6, 50), rng.uniform(-.2, 1.5, 50), np.zeros(50)]
check("picture to ground and back, m", abs(to_ground(p, size, project(p, size, X)) - X).max(), 1e-9)

b = np.array(r["bounces"]["B"]["flight"])
check("path meets the ground at contact, m", abs(path(b, [b[0], b[0] + CONTACT], R, G, CONTACT)[:, 2] - R).max(), 1e-9)
check("patch of a ball pressed in 5 mm, m", abs(patch_radius(.005 * np.pi, 1, .033) - np.sqrt(.033 ** 2 - .028 ** 2)), 1e-9)

# Film a known bounce, blur its outlines by a pixel, and find it again from a start 2 cm away.
a = np.linspace(0, 2 * np.pi, 120, endpoint=False)[:, None]
ring = np.c_[np.cos(a), np.sin(a)]
off = []
for _ in range(10):
    true = b + np.r_[rng.uniform(-.3, .3), rng.uniform(-.02, .02, 2), np.zeros(6)]
    seen = []
    for n in range(int(b[0]) - 4, int(b[0]) + 6):
        if abs(n - true[0] - CONTACT / 2) < .42:
            continue
        P = path(true, n, R, G, CONTACT)[0]
        u, rad, c, A = outlines(p, size, P, sun, R)
        shade = c + ring @ A.T
        seen.append((n, u + ring * rad + rng.normal(0, 1, (120, 2)), shade + rng.normal(0, 1, (120, 2))))

    def error(v):
        out = []
        for n, bp, sp in seen:
            P = path(v, n, R, G, CONTACT)[0]
            out += [ball_error(p, size, P, R, bp) / 3 / KERNEL, shadow_error(p, size, P, R, sun, sp) / 2 / KERNEL]
        return np.concatenate(out)
    s = least_squares(error, true + np.r_[.2, .02, -.02, [.002] * 6], loss="soft_l1", x_scale="jac")
    off.append(abs(s.x[2] - true[2]) * 1e3)
check("landing spot of ten made-up bounces, worst, mm", max(off), 1.0)

assert set(r["bounces"]) == set(BOUNCES), "results.json is older than bounces.json: run pipeline/bounce.py"
clay = json.loads((ROOT / "clay.json").read_text())
assert site["error_mm"] == clay["landing_error_mm"], "website shows an older error: run pipeline/export.py"
assert all(abs(m["mark_minus_fit_mm"]) <= clay["landing_error_mm"] for m in clay["marks"].values()), "a mark lies outside the stated error"
assert [verdict(g, 10) for g in (-11, -10, -6, -5, 0, 5, 6, 10, 11)] == ["touched"] + ["probably touched"] * 2 + ["close"] * 3 + ["probably missed"] * 2 + ["missed"]
for s in site["bounces"]:
    v = r["bounces"][s["id"]]
    hi, lo = v["tape"]
    y = v["contact"][1]
    gap = max(y - hi, lo - y) * 1e3 if not lo < y < hi else -min(hi - y, y - lo) * 1e3
    check(f"{s['id']}: saved gap follows from the saved positions, mm", abs(gap - v["patch_radius_mm"] - v["gap_mm"]), .11)
    assert all(s[k] == v[k] for k in ("gap_mm", "patch_radius_mm")), f"website shows older numbers for {s['id']}: run pipeline/export.py"
    assert s["verdict"] == verdict(v["gap_mm"], site["error_mm"])
    assert len(s["ball"]["wide"]) == len(s["ball"]["close"]) == s["frames"]
print("website matches results.json")
