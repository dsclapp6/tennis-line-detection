"""Makes everything the website shows, from the films, results.json and clay.json.

    python pipeline/export.py

Per bounce: a wide clip and a close one, the ground seen from above for the 3D view, the mark in the clay, and
web/bounces.json with the flights. Clips run at the speed the film was shot, and are held steady on the ground.
"""
import json
from fractions import Fraction

import av
import cv2
import numpy as np

from bounce import CONTACT, G, World, cam, clean, ground
from calibrate import LINES_APART
from clay import before_after, lasting
from footage import BOUNCES, FILMS, REAL_FPS, ROOT, WORK, frame
from geometry import outlines, path, project

SHOWN = ["D", "H", "J", "A", "I"]       # order on the page
OUT, CLIP = ROOT / "web", (1080, 810)
VIEW = 100                              # mm to each side in the mark picture and the straight-down 3D view, or more to reach the line
LEAD = 15                               # frames shown before the bounce, even if the ball is still out of the picture


def write_clip(path, pictures):
    with av.open(str(path), "w", options={"movflags": "+faststart"}) as c:
        s = c.add_stream("libx264", rate=REAL_FPS)
        s.width, s.height, s.pix_fmt = *CLIP, "yuv420p"
        s.time_base = Fraction(1, REAL_FPS)
        s.options = {"crf": "21", "preset": "slow", "g": "5", "bf": "0"}
        s.codec_context.color_range = 1
        for im in pictures:
            c.mux(s.encode(av.VideoFrame.from_ndarray(im, format="bgr24")))
        c.mux(s.encode())


def crop_for(size, at, width, low=.7):
    """A 4:3 window with `at` in the middle and low down, kept inside the picture. Returns the map to clip pixels."""
    w = min(width, size[0] - 40, (size[1] - 40) * 4 / 3)
    h = w * .75
    x = np.clip(at[0] - w / 2, 20, size[0] - 20 - w)
    y = np.clip(at[1] - h * low, 20, size[1] - 20 - h)
    s = CLIP[0] / w
    return np.array([[s, 0, -s * x], [0, s, -s * y], [0, 0, 1.]])


def export(name, r):
    v, b = r["bounces"][name], BOUNCES[name]
    film, still, sun, R = b["film"], np.array(r["cameras"][b["film"]]), np.array(r["sun"][b["film"]]), r["radius"]
    size, flight, ref, maps = FILMS[film]["size"], np.array(v["flight"]), b["frame"], ground(film)
    hold = {n: np.linalg.inv(maps[str(ref)]) @ maps[str(n)] for n in range(b["clip"][0], b["clip"][1] + 1)}

    def seen(n):
        u, rad, _, _ = outlines(cam(still, film, n), size, path(flight, n, R, G, CONTACT)[0], sun, R)
        return cv2.perspectiveTransform(u[None, None], hold[n])[0, 0], rad
    at, rad = seen(ref)
    views = dict(wide=crop_for(size, at, 2900 if size[0] > size[1] else 2120, .75), close=crop_for(size, at, 17 * rad))
    # the clip holds one bounce only: it stops short of the bounces before and after, where the fitted flight ends too
    t0, down, up = flight[0], flight[5], flight[8]
    b0, b1 = max(b["clip"][0], int(np.ceil(t0 + 2 * down / G)) + 1), min(b["clip"][1], int(t0 + CONTACT + 2 * up / G) - 1)
    within = lambda n: (lambda c: 0 < c[0] < CLIP[0] and 25 < c[1] < CLIP[1])(cv2.perspectiveTransform(seen(n)[0][None, None], views["wide"])[0, 0])
    first = last = ref
    while first > ref - 25 and first > b0 and (first > ref - LEAD or within(first - 1)):
        first -= 1
    while last < ref + 25 and last < b1 and within(last + 1):
        last += 1
    marks = {}
    for kind, V in views.items():
        pics = [cv2.warpPerspective(frame(film, n), V @ hold[n], CLIP, flags=cv2.INTER_AREA if V[0, 0] < .7 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE) for n in range(first, last + 1)]
        write_clip(OUT / f"clips/{name}-{kind}.mp4", pics)
        marks[kind] = []
        for n in range(first, last + 1):
            c, rr = seen(n)
            c = cv2.perspectiveTransform(c[None, None], V)[0, 0]
            marks[kind].append([round(float(c[0] / CLIP[0]), 4), round(float(c[1] / CLIP[1]), 4), round(float(rr * V[0, 0] / CLIP[0]), 4)])
        if kind == "wide":
            cv2.imwrite(str(OUT / f"clips/{name}.jpg"), cv2.resize(pics[ref - first - 2], (480, 360), interpolation=cv2.INTER_AREA), [1, 82])
    x, y = v["contact"]
    # the real ground, flattened, for the 3D view
    g = np.arange(-300, 300, .5) / 1e3
    gx, gy = np.meshgrid(x + g, y - g)
    uv = project(still, size, np.c_[gx.ravel(), gy.ravel(), 0 * gx.ravel()])
    uv = cv2.perspectiveTransform(uv[None], np.linalg.inv(maps["clean"]))[0].reshape(*gx.shape, 2).astype(np.float32)
    flat = cv2.remap(clean(film), uv[..., 0], uv[..., 1], cv2.INTER_LINEAR)
    # beyond the edge of the film there is no ground to show: fade into its average colour
    filmed = cv2.erode((flat.sum(-1) > 0).astype(np.uint8), np.ones((9, 9)), borderValue=1)
    fade = np.clip(cv2.distanceTransform(cv2.copyMakeBorder(filmed, 1, 1, 1, 1, cv2.BORDER_REPLICATE), cv2.DIST_L2, 5)[1:-1, 1:-1] / 80, 0, 1)[..., None]
    flat = (flat * fade + np.median(flat[filmed > 0], 0) * (1 - fade)).astype(np.uint8)
    cv2.imwrite(str(OUT / f"clips/{name}-ground.jpg"), flat, [1, 84])
    blue, green, red = np.median(flat, (0, 1)).astype(int)
    # the mark: the clay after the bounce, with what changed since before the bounce made stronger
    view = max(VIEW, round((v["gap_mm"] + v["patch_radius_mm"] + r["tape_mm"] + 10) / .75))
    before, after = before_after({film: still}, name, x, y, step=view / 400, reach=view)
    change = cv2.GaussianBlur(lasting(before, after), (0, 0), 2)
    after[after.sum(-1) == 0] = np.median(after[after.sum(-1) > 0], 0)
    k = 100  # an eighth off the top and bottom: 4:3, like the 3D view beside it
    cv2.imwrite(str(OUT / f"clips/{name}-mark.jpg"), np.clip(after + 3 * change, 0, 255).astype(np.uint8)[k:-k], [1, 86])
    keep = {k: v[k] for k in ("gap_mm", "patch_radius_mm")}
    clay = json.loads((ROOT / "clay.json").read_text())
    return dict(id=name, **keep, verdict=clay["verdicts"][name], clay_mm=abs(clay["marks"][name]["mark_minus_fit_mm"]), clay_repeat_mm=clay["marks"][name]["repeat_mm"], view=view, ground=f"#{red:02x}{green:02x}{blue:02x}", fps=REAL_FPS, frames=last - first + 1, flight=[flight[0] - first, *flight[1:]], contact=v["contact"], tape=v["tape"], sun=sun.tolist(), ball=marks)


def picture(path, im, box):
    x, y, w = box
    im = im[int(y):int(y + w * .625), int(x):int(x + w)]
    cv2.imwrite(str(path), cv2.resize(np.clip(im, 0, 255).astype(np.uint8), (800, 500), interpolation=cv2.INTER_AREA), [1, 84])


def curve(im, pts, colour, wide):
    cv2.polylines(im, [np.round(np.asarray(pts) * 8).astype(int)], True, colour, wide, cv2.LINE_AA, 3)


def steps(r):
    """One picture per stage for "How it's built", each drawn from that stage's own output."""
    film, name = "5740606", "B"
    size, still, sun, R = FILMS[film]["size"], np.array(r["cameras"][film]), np.array(r["sun"][film]), r["radius"]
    a = np.linspace(0, 2 * np.pi, 120)[:, None]
    ring = np.c_[np.cos(a), np.sin(a)]
    # 1. a frame, and the same view with everything that moves averaged away
    other, n = "5740599", 89
    M = np.linalg.inv(ground(other)[str(n)]) @ ground(other)["clean"]
    f, c = frame(other, n).copy(), cv2.warpPerspective(clean(other), M, FILMS[other]["size"])
    f[:, 2328:] = c[:, 2328:]
    f[:, 2322:2334] = 255
    picture(OUT / "steps/1.jpg", f, (600, 0, 3456))
    # 2. the camera solve: predicted tape edges, ball outlines and shadows, drawn on the still picture
    w = World([])
    im = cv2.imread(str(WORK / film / "late.png"))
    q = w.still
    _, _, p, s, rad = w.of(q, name)
    for y0 in (0, q[0], LINES_APART, LINES_APART + q[0]):
        cv2.polylines(im, [np.round(project(p, size, np.array([[x, y0, 0] for x in np.linspace(-1, 4, 60)])) * 8).astype(int)], False, (255, 120, 0), 5, cv2.LINE_AA, 3)
    for x, y in q[w.scene.at[film]["balls"]].reshape(-1, 2):
        u, rr, c, A = outlines(p, size, np.array([x, y, rad]), s, rad)
        curve(im, u + ring * rr, (255, 120, 0), 5)
        curve(im, c + ring @ A.T, (255, 120, 0), 5)
    picture(OUT / "steps/2.jpg", im, (0, 1150, 2160))
    # 3. outlines found in one frame (dots) and the flight that explains them (lines)
    w.q, w.flights[name] = w.q.copy(), np.array(r["bounces"][name]["flight"])
    w.q[w.scene.at[film]["cam"]], w.q[2] = still, R
    w.q[w.scene.at[film]["sun"]] = (sun / -sun[2])[:2]
    w.look(name, 1.22)
    n = 75
    im = frame(film, n).copy()
    P = path(w.flights[name], np.arange(66, 85, .1), R, G, CONTACT)
    cv2.polylines(im, [np.round(project(cam(still, film, n), size, P) * 8).astype(int)], False, (255, 255, 255), 4, cv2.LINE_AA, 3)
    u, rr, c, A = outlines(cam(still, film, n), size, w.ball(w.flights[name], n, R), sun, R)
    curve(im, u + ring * rr, (255, 120, 0), 4)
    curve(im, c + ring @ A.T, (255, 120, 0), 4)
    for pts in w.seen[name][n]:
        for x, y in pts:
            cv2.circle(im, (round(x), round(y)), 2, (255, 255, 255), -1, cv2.LINE_AA)
    picture(OUT / "steps/3.jpg", im, (u[0] - 450, u[1] - 200, 1000))
    # 4. what changed in the clay
    d = np.load(WORK / "change_A.npy").mean(-1)
    d = cv2.resize(np.clip(128 + 7 * d, 0, 255).astype(np.uint8), (800, 800), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(str(OUT / "steps/4.jpg"), d[150:650], [1, 84])


def main():
    for d in ("clips", "steps"):
        (OUT / d).mkdir(exist_ok=True)
    r = json.loads((ROOT / "results.json").read_text())
    out = dict(radius=r["radius"], gravity=G, onGround=CONTACT, error_mm=json.loads((ROOT / "clay.json").read_text())["landing_error_mm"], bounces=[export(n, r) for n in SHOWN])
    (OUT / "bounces.json").write_text(json.dumps(out))
    steps(r)


if __name__ == "__main__":
    main()
