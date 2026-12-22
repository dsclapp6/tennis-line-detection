"""Draws the pictures in README.md from the program's own results on simulated footage. First:

    .venv/bin/python synth.py clips/demo
    .venv/bin/python bench.py run && .venv/bin/python bench.py run --fast
"""
import glob
import pickle
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import call
import vision
from model import ball_at, centre, footprint, look_at, project

W, H, WIDE = 860, 480, 1760                     # drawn at twice the size it is shown
THEMES = {"light": dict(paper="#ffffff", ink="#1f2328", mute="#59636e", rule="#d1d9e0", court="#e4e8e1", line="#ffffff", accent="#4d7c0f"),
          "dark": dict(paper="#0d1117", ink="#f0f6fc", mute="#9198a1", rule="#3d444d", court="#24281f", line="#f4f5ec", accent="#d8f032")}
OPTIC = (216, 240, 50)


def font(size, bold=True):
    return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=int(bold))


def tag(img, words, x, y, anchor="ls"):
    """White words on a picture, with a soft shadow so they read on light ground."""
    shadow = Image.new("L", img.size)
    ImageDraw.Draw(shadow).text((x, y), words, 255, font(28), anchor=anchor, stroke_width=4)
    img.paste((0, 0, 0), mask=shadow.filter(ImageFilter.GaussianBlur(5)).point(lambda v: v * 0.7))
    ImageDraw.Draw(img).text((x, y), words, (255, 255, 255), font(28), anchor=anchor)


def smooth_line(d, pts, color, width):
    pts = [tuple(p) for p in pts]
    d.line(pts, color, width, joint="curve")


def dot(d, p, r, color):
    d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), color)


def calibrate(o, bg):
    """One camera's picture with the markers it found."""
    s = max(W / bg.shape[1], H / bg.shape[0])
    gray = cv2.cvtColor(cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2RGB)
    pic = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    img = Image.fromarray(pic[-H:, :W])
    d, up = ImageDraw.Draw(img), pic.shape[0] - H
    for u, v in o["marks"].values():
        x, y = u * s, v * s - up
        d.line((x - 22, y, x + 22, y), OPTIC, 5)
        d.line((x, y - 22, x, y + 22), OPTIC, 5)
    tag(img, "simulated footage", 20, H - 20)
    return img


def sync(t, obs, light, times):
    """How bright each camera's picture is, on its own clock. The flash comes at a different moment in each."""
    img = Image.new("RGB", (W * 2, H * 2), t["paper"])
    d, px = ImageDraw.Draw(img), lambda s: 170 + (s - .03) / .15 * (W * 2 - 230)
    at = []
    for k, (o, b, ts) in enumerate(zip(obs, light, times)):
        y0 = 290 + 280 * k
        d.line((170, y0, W * 2 - 60, y0), t["rule"], 3)
        d.text((40, y0 - 8), o["name"], t["ink"], font(72), anchor="ls")
        m = (ts > .03) & (ts < .18)
        smooth_line(d, np.c_[px(ts[m]), y0 - 14 - 170 * (b[m] / b[m].max()).clip(0)], t["mute"], 7)
        at.append((px(o["flash"]), y0))
    for x, y0 in at:
        d.line((x, y0 - 215, x, y0), t["accent"], 9)
    d.text((170, H * 2 - 40), "brightness, each on its own clock: the same flash, three times", t["mute"], font(50, False), anchor="ls")
    return img.resize((W, H), Image.LANCZOS)


def find(o, bg, folder, tb):
    """The ball in one frame, pixel by pixel, and how much of each pixel is ball."""
    k = np.argmin(np.abs(o["t"] - tb))
    frame = next(im for ts, im in vision.frames(o["clip"]) if abs(ts - o["t"][k]) < 1e-6)
    u, v = o["uv"][k]
    n, m = 56, 60
    x0, y0 = int(u) - n // 2, int(v) - m // 2
    box = np.s_[y0:y0 + m, x0:x0 + n]
    crop = frame[box]
    yellow = cv2.subtract(cv2.min(crop[..., 1], crop[..., 2]), crop[..., 0])
    cover = vision.ball_cover(crop.astype(np.float32), bg[box].astype(np.float32), yellow)
    assert np.hypot((np.mgrid[box][1] * cover).sum() / cover.sum() - u, (np.mgrid[box][0] * cover).sum() / cover.sum() - v) < .3
    img, cell = Image.new("RGB", (W, H)), H // m
    half = (W - 8) // 2
    for j, p in enumerate((crop[..., ::-1], np.repeat((cover * 235 + 14)[..., None], 3, 2).astype(np.uint8))):
        big = Image.fromarray(p).resize((n * cell, m * cell), Image.NEAREST)
        big = big.crop(((n * cell - half) // 2, (m * cell - H) // 2, (n * cell - half) // 2 + half, (m * cell - H) // 2 + H))
        img.paste(big, (j * (half + 8), 0))
        cx, cy = ((q - q0 + .5) * cell - off for q, q0, off in ((u, x0, (n * cell - half) // 2), (v, y0, (m * cell - H) // 2)))
        cx += j * (half + 8)
        d = ImageDraw.Draw(img)
        for a, w, c in ((30, 9, (0, 0, 0)), (28, 5, (255, 255, 255) if j == 0 else (150, 170, 20))):
            d.line((cx - a, cy, cx + a, cy), c, w)
            d.line((cx, cy - a, cx, cy + a), c, w)
    tag(img, "what the camera sees", 20, H - 20)
    tag(img, "how much is ball", half + 28, H - 20)
    return img, half


def fit(t, r):
    """Where the three cameras stand, their lines of sight, and the path fitted through the crossings."""
    img = Image.new("RGB", (W * 2, H * 2), t["paper"])
    d = ImageDraw.Draw(img)
    eye = np.array([6.6, -6.6, 5.6])
    R, tv = look_at(eye, [-.25, -.1, .35])
    k = [1900, W, H, 0, 0, 0, 0]
    pr = lambda X: project(k, cv2.Rodrigues(R)[0].ravel(), tv, np.atleast_2d(np.asarray(X, float)))
    quad = lambda x0, x1, y0, y1: [tuple(p) for p in pr([[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0]])]
    d.polygon(quad(-9, 3.2, 0, 9), t["court"])
    d.polygon(quad(-9, 3.2, 0, .05), t["line"] if t["paper"] != "#ffffff" else t["mute"])
    b = r["b"]
    path = lambda a, z: ball_at(b, b[2] + np.linspace(a, z, 80))
    times = b[2] + np.array([-.030, -.018, -.006, .012, .024])
    for c in r["cams"]:
        C = centre(np.asarray(c["rvec"]), np.asarray(c["tvec"]))
        foot, top = pr([[C[0], C[1], 0], C])
        for X in ball_at(b, times):
            smooth_line(d, pr([C, X]), t["mute"], 2)
        d.line((*foot, *top), t["ink"], 5)
        d.rectangle((top[0] - 17, top[1] - 13, top[0] + 17, top[1] + 13), t["ink"])
    smooth_line(d, pr(path(-.045, .045)), t["accent"], 9)
    for X in ball_at(b, times):
        dot(d, pr(X)[0], 13, t["accent"])
    d.text((40, H * 2 - 40), "three cameras, one ball path", t["mute"], font(50, False), anchor="ls")
    return img.resize((W, H), Image.LANCZOS)


def verdict(t, r, phone):
    """The mark from straight above, true to scale. The line runs up the picture, the court is on the right."""
    w, h, s, court, mid = (720, 520, 5.4, 66, 700) if phone else (WIDE, 480, 9.6, 92, 480)   # s is pixels for one millimeter
    img = Image.new("RGB", (w * 2, h * 2), t["paper"])
    top = 320 if phone else 0
    edge = w * 2 - court * s                     # where the line's outer edge is
    fx, fy, fa = (q * 1e3 for q in footprint(r["b"]))
    d = ImageDraw.Draw(img)
    d.rectangle((edge, top, w * 2, h * 2), t["court"])
    d.rectangle((edge, top, edge + 50 * s, h * 2), "#c9cfc4" if t["paper"] == "#ffffff" else t["line"])
    shape = Image.new("L", img.size)
    e = ImageDraw.Draw(shape)
    for x, y, a in zip(*(np.interp(np.linspace(0, 40, 600), np.arange(41), q) for q in (fx, fy, fa))):
        dot(e, (edge + y * s, mid - (x - fx.mean()) * s), a * s, 255)
    img.paste(Image.new("RGB", img.size, "#5f6b1a" if t["paper"] == "#ffffff" else "#8d9c22"), mask=shape)
    far, sd = r["margin_mm"], 1.96 * r["sd_mm"]
    tip, y, dark = edge + far * s, top + (60 if phone else 115), "#1f2328"
    d.line((edge, top, edge, h * 2), t["accent"], 8)
    d.line((tip - sd * s, y, tip + sd * s, y), dark, 7)
    for x in (tip - sd * s, tip + sd * s):
        d.line((x, y - 20, x, y + 20), dark, 7)
    dot(d, (tip, y), 14, dark)
    for q in range(y + 40, mid, 26):
        d.line((tip, q, tip, q + 12), dark, 4)
    d.text((0, 20), r["call"], t["accent"], font(170), anchor="lt")
    d.text((0, 220), f"by {far:.0f} mm, give or take {sd:.0f}", t["ink"], font(64), anchor="lt")
    d.text((edge + fy.mean() * s, mid), "mark", "#ffffff" if t["paper"] == "#ffffff" else dark, font(56), anchor="mm")
    d.text((edge - 30, h * 2 - 44), "out", t["mute"], font(56), anchor="rs")
    d.text((edge + 25 * s, h * 2 - 44), "line", dark, font(56), anchor="ms")
    if not phone:
        d.text((edge + 71 * s, h * 2 - 44), "court", t["mute"], font(56), anchor="ms")
    return img.resize((w, h), Image.LANCZOS)


def steps():
    folder = str(ROOT / "clips/demo")
    s, obs = call.observe(folder)
    r = call.solve(s, obs)
    assert (r["call"], round(r["margin_mm"]), round(1.96 * r["sd_mm"]), round(r["speed_kmh"])) == ("IN", 19, 10, 173)   # as in the demo
    seen = [vision.scan(o["clip"], None) for o in obs]
    light = [np.median(q - np.median(q, 0), axis=(1, 2)) for _, _, q in seen]
    pic1 = calibrate(obs[1], seen[1][0])
    pic3, half = find(obs[1], seen[1][0], folder, r["b"][2] - r["offsets"][1] - .02)
    for theme, t in THEMES.items():
        three = pic3.copy()
        ImageDraw.Draw(three).rectangle((half, 0, half + 7, H), t["paper"])
        pics = [pic1, sync(t, obs, light, [q[1] for q in seen]), three, fit(t, r)]
        for phone in (False, True):
            names, gap, top, w = ("Calibrate", "Sync", "Find the ball", "Fit the bounce", "Call"), 40, 64, 720 if phone else WIDE
            h, last = (round(H * 720 / W), 520) if phone else (H, 480)
            rows = 4 if phone else 2
            sheet = Image.new("RGB", (w, rows * (h + top + gap) + top + last), t["paper"])
            d = ImageDraw.Draw(sheet)
            for k, name in enumerate(names):
                x, y = (0, k * (h + top + gap)) if phone else (k % 2 * (W + gap) if k < 4 else 0, k // 2 * (h + top + gap))
                d.text((x, y + 36), str(k + 1), t["accent"], font(34), anchor="ls")
                d.text((x + 34, y + 36), name, t["ink"], font(34), anchor="ls")
                p = verdict(t, r, phone) if k == 4 else pics[k].resize((720, h), Image.LANCZOS) if phone else pics[k]
                sheet.paste(p, (x, y + top))
            sheet.save(ROOT / f"docs/how-it-works-{'phone-' * phone}{theme}.webp", quality=88, method=6)


def solved():
    """(true distance, answer, call) in mm for every bounce of both benchmark sets."""
    rows = []
    for p in sorted(glob.glob(str(ROOT / "bench/*.pkl"))) + sorted(glob.glob(str(ROOT / "bench/fast/*.pkl"))):
        truth, s, obs = pickle.load(open(p, "rb"))
        r = call.solve(s, obs)
        rows.append((truth["margin_mm"], r["margin_mm"], r["call"]))
    return rows


def dots(rows):
    """Every tested bounce as a dot, at its true distance from the line's outer edge."""
    wrong = sum(c in ("IN", "OUT") and (c == "IN") != (d > 0) for d, _, c in rows)
    close = [abs(d) for d, _, c in rows if c.startswith("TOO")]
    assert (len(rows), wrong, len(close)) == (100, 0, 24) and max(close) < 7                 # as in the README
    for theme, t in THEMES.items():
        for phone in (False, True):
            w, r, fs, span = (360, 3.6, 12, 26) if phone else (880, 6.5, 15, 44)
            base, mid, s = (150, w / 2, (w / 2) / span) if phone else (190, w / 2, (w / 2) / span)
            h, o = base + (72 if phone else 78), []
            say = lambda x, y, words, color, anchor="middle", bold=False: o.append(
                f'<text x="{x:.1f}" y="{y}" fill="{t[color]}" text-anchor="{anchor}" font-size="{fs}"{" font-weight=\"600\"" if bold else ""}>{words}</text>')
            o.append(f'<rect x="{mid}" y="{base}" width="{w - mid}" height="14" fill="{t["mute"]}" opacity=".35"/>')
            o.append(f'<path d="M0 {base}H{w}" stroke="{t["rule"]}" stroke-width="1.5"/><path d="M{mid} 34V{base + 14}" stroke="{t["accent"]}" stroke-width="2"/>')
            placed = []
            for d, _, c in sorted(rows, key=lambda q: abs(q[0])):
                x, y = mid + d * s, base - r - 3
                if abs(d) > span - r / s:
                    continue
                while any((x - a) ** 2 + (y - b) ** 2 < (2 * r + 1) ** 2 for a, b in placed):
                    y -= .5
                placed.append((x, y))
                look = f'fill="{t["paper"]}" stroke="{t["mute"]}" stroke-width="1.5"' if c.startswith("TOO") else f'fill="{t["accent" if c == "IN" else "ink"]}"'
                o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r - .75 if c.startswith("TOO") else r}" {look}/>')
            assert min(y for _, y in placed) > 40
            say(0, 20, "called out", "ink", "start", True)
            say(mid, 20, "too close to call", "mute", bold=True)
            say(w, 20, "called in", "accent", "end", True)
            for m in (-20, -10, 0, 10, 20) if phone else (-40, -30, -20, -10, 0, 10, 20, 30, 40):
                say(mid + m * s, base + 14 + fs + 5, f"{abs(m)}" + (" mm" if m == 0 else ""), "mute")
            beyond = [sum(sign * d > span - r / s for d, _, _ in rows) for sign in (-1, 1)]
            say(0, h - 6, f"{beyond[0]} more farther out", "mute", "start")
            say(w, h - 6, f"{beyond[1]} more farther in", "mute", "end")
            say(mid, h - 6, "simulated" if phone else "100 simulated bounces, by true distance from the line", "mute")
            (ROOT / f"docs/calls-{'phone-' * phone}{theme}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif">'
                f'<rect width="{w}" height="{h}" fill="{t["paper"]}"/>{"".join(o)}</svg>\n')


if __name__ == "__main__":
    steps()
    dots(solved())
