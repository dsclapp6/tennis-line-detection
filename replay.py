"""Broadcast-style replay of a call: the camera views, the 3D flight, then a push-in on the mark.

Everything drawn comes from the fit in call.py. Dots are measured ball positions, the ribbon is the fitted path.
"""
import os
import av
import cv2
import matplotlib
import numpy as np
import pygfx as gfx
from PIL import Image, ImageDraw, ImageFont
from rendercanvas.offscreen import RenderCanvas
import vision
from model import ball_at, footprint, look_at, project, triangulate

W, H, OUT_FPS = 1600, 900, 30
SLOW = 22                                   # flight plays at 1/22 speed
INTRO, PUSH, HOLD = 3.0, 1.8, 4.5           # seconds
PANEL = (400, 225)                          # camera views down the left side
COURT, OUTSIDE, LINE = (148, 94, 40), (84, 104, 52), (238, 242, 244)      # BGR
SKY, BALL = (38, 27, 20), (62, 236, 214)
INK, DIM = (245, 245, 245), (190, 182, 176)
COLOURS = {"IN": (96, 190, 70), "OUT": (66, 66, 226), "TOO CLOSE TO CALL": (40, 176, 245)}
SUN = np.array([.36, .50, .79]) / np.linalg.norm([.36, .50, .79])          # matches the stadium picture
NET_Y = 11.885                              # baseline to net
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
FONT_DIR = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")       # DejaVu Sans, shipped with matplotlib
FONTS = {}


def texts(img, items):
    """Draw (string, (x, y), size, colour, bold, anchor) items in one go. Anchors are Pillow's."""
    pic = Image.fromarray(img[..., ::-1])
    draw = ImageDraw.Draw(pic)
    for s, xy, size, col, bold, anchor in items:
        if (size, bold) not in FONTS:
            FONTS[size, bold] = ImageFont.truetype(f"{FONT_DIR}/DejaVuSans{'-Bold' if bold else ''}.ttf", size)
        draw.text(xy, s, tuple(col[::-1]), FONTS[size, bold], anchor)
    img[:] = np.asarray(pic)[..., ::-1]


def ease(u):
    u = np.clip(u, 0, 1)
    return u * u * (3 - 2 * u)


def blend(img, colour, alpha):
    return img + (np.array(colour, np.float32) - img) * alpha[..., None]


def poly(img, pts, colour, width):
    cv2.polylines(img, [np.round(pts * 16).astype(np.int32)], False, colour, width, cv2.LINE_AA, 4)


class View(gfx.Camera):
    """A pygfx camera with the same f, centre and pose as the rest of the picture, so models land on the right pixels."""

    def _update_projection_matrix(self):
        f, cx, near, far = .95 * W, self.cx, .05, 200
        return np.array([[2 * f / W, 0, 1 - 2 * cx / W, 0], [0, 2 * f / H, 0, 0],
                         [0, 0, far / (near - far), near * far / (near - far)], [0, 0, -1, 0]])


class Scene:
    """One bounce on a full court. Court lines, mark and shadows are worked out exactly for each pixel;
    net, ball, stadium and asphalt grain are ready-made models and pictures (see assets/CREDITS.md)."""

    def __init__(self, r, line_w, dots):
        self.r, self.b, self.line_w, self.dots = r, r["b"], line_w, dots
        fx, fy, fa = footprint(self.b)
        self.mark = np.array([fx.mean(), fy.mean(), 0])
        self.mid = np.array([self.mark[0] - 1.6, NET_Y], np.float32)       # where the net's middle is
        # how far each 0.5 mm cell around the mark is outside the contact patch, in metres
        g = np.arange(-400, 400) * .0005
        X, Y = np.meshgrid(self.mark[0] + g, self.mark[1] + g)
        self.far = np.min([np.hypot(X - x, Y - y) - a for x, y, a in zip(fx, fy, fa)], 0).astype(np.float32)
        self.around = np.uint8(255 * (cv2.imread(f"{ASSETS}/stadium.jpg") / 255) ** .72)      # the photo is a little dark
        grain = cv2.imread(f"{ASSETS}/asphalt.jpg", 0).astype(np.float32)
        self.grain = (grain - cv2.GaussianBlur(grain, (0, 0), 40, borderType=cv2.BORDER_REFLECT)) / grain.std()

        self.canvas = RenderCanvas(size=(W, H), pixel_ratio=1)
        self.gpu = gfx.renderers.WgpuRenderer(self.canvas, pixel_scale=4)
        self.view = View()
        stand = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])        # models have y up, we have z up
        self.net, self.ball = (gfx.load_gltf(f"{ASSETS}/{n}.glb", quiet=True).scene for n in ("net", "ball"))
        self.net.local.matrix = np.array([[1, 0, 0, self.mid[0]], [0, 1, 0, self.mid[1]], [0, 0, 1, 0], [0, 0, 0, 1.0]]) @ stand
        self.ball_turn = stand
        self.layers = []
        for model in (self.net, self.ball):
            sun = gfx.DirectionalLight(intensity=3.2); sun.local.position = SUN * 50
            layer = gfx.Scene(); layer.add(model, sun, gfx.AmbientLight(intensity=1.1))
            self.layers.append(layer)

    def paste(self, img, layer, alpha=1.0):
        """Render one model layer and lay it over the picture."""
        self.gpu.render(layer, self.view, flush=False)
        self.gpu.flush()
        rgba = np.asarray(self.gpu.snapshot())
        rgba = cv2.resize(rgba, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32)
        m = rgba[..., 3] > 0
        a = rgba[m][:, 3:] / 255 * alpha
        img[m] = np.clip(img[m] * (1 - a) + rgba[m][:, 2::-1] * alpha, 0, 255).astype(np.uint8)

    def sky(self, d):
        """The stadium picture in directions d (last axis x, y, z)."""
        h, w = self.around.shape[:2]
        u = (np.arctan2(d[..., 0], d[..., 1]) / (2 * np.pi) + .5) * w
        v = (.5 - np.arctan2(d[..., 2], np.hypot(d[..., 0], d[..., 1])) / np.pi) * h
        return cv2.remap(self.around, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32)

    def draw(self, eye, target, cx, t, close=0.0):
        """One picture from eye towards target. close fades in the measuring graphics."""
        R, tv = look_at(eye, target)
        f = .95 * W
        k = np.array([f, cx, H / 2, 0, 0, 0, 0])
        rv = cv2.Rodrigues(R)[0].ravel()
        pr = lambda X: project(k, rv, tv, np.atleast_2d(X))
        eye = np.asarray(eye, np.float32)

        # where each pixel's ray meets the ground
        u, v = np.meshgrid(((np.arange(W) - cx) / f).astype(np.float32), ((np.arange(H) - H / 2) / f).astype(np.float32))
        d = np.dstack([u, v, np.ones_like(u)]) @ R.astype(np.float32)
        s = np.where(d[..., 2] < -1e-3, -eye[2] / np.minimum(d[..., 2], -1e-3), 1e4).astype(np.float32)
        x, y = (eye[i] + d[..., i] * s for i in (0, 1))
        floor = d[..., 2] < -1e-3
        # the stadium picture was taken from head height; lay its grass on the ground around the court
        around = d.copy()
        around[floor] = np.stack([x - self.mid[0], y - self.mid[1], np.full_like(x, -1.7)], -1)[floor]
        img = self.sky(around)

        # court paint. cover() is the share of a pixel between lo and hi, so distant lines fade instead of flickering
        size = [np.maximum(sum(np.abs(g) for g in np.gradient(q)), 1e-6) for q in (x, y)]

        def cover(q, lo, hi, p):
            return np.clip((np.minimum(hi, q + p / 2) - np.maximum(lo, q - p / 2)) / p, 0, 1) * floor
        X, Y, px, py, w = np.abs(x - self.mid[0]), np.abs(y - self.mid[1]), *size, self.line_w
        across = lambda lo, hi: cover(X, lo, hi, px)
        along = lambda lo, hi: cover(Y, lo, hi, py)
        img = blend(img, OUTSIDE, across(-1, 9.14) * along(-1, 18.29))
        img = blend(img, COURT, across(-1, 5.485) * along(-1, NET_Y))
        half = .025
        paint = np.max([across(-1, 5.485) * along(NET_Y - w, NET_Y),                                  # baselines
                        np.maximum(across(5.435, 5.485), across(4.065, 4.115)) * along(-1, NET_Y),    # sidelines
                        across(-1, 4.115) * along(6.35, 6.40),                                        # service lines
                        across(-1, half) * np.maximum(along(-1, 6.40), along(NET_Y - .1, NET_Y))], 0)  # centre line and marks
        img = blend(img, LINE, paint)
        pix = np.hypot(px, py) / 1.4
        on = (across(-1, 9.14) * along(-1, 18.29)) * np.clip(.006 / pix, 0, 1) * np.clip(pix / .002, 0, 1)
        grain = cv2.remap(self.grain, (x * 512 % 512).astype(np.float32), (y * 512 % 512).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        img *= (1 + .07 * grain * on)[..., None]

        # shadow of the net: follow the ray to the sun until it reaches the net
        up = (self.mid[1] - y) / SUN[1]
        under = (up > 0) & (up * SUN[2] < 1.0) & (np.abs(x + up * SUN[0] - self.mid[0]) < 6.4) & floor
        img *= (1 - .28 * under)[..., None]
        if t >= self.b[2] + self.b[15] / 2:
            mx, my = (((q - m) / .0005 + 400).astype(np.float32) for q, m in ((x, self.mark[0]), (y, self.mark[1])))
            far = cv2.remap(self.far, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
            img = blend(img, (46, 38, 34), .82 * np.clip(.5 - far / pix, 0, 1) * floor)
        if close > 0:
            d0, e = self.r["margin_mm"] / 1e3, 1.96 * self.r["sd_mm"] / 1e3
            img = blend(img, (60, 190, 255), .38 * close * cover(y, d0 - e, d0 + e, py))
        ball, rad = ball_at(self.b, t)[0], self.b[16]
        if close < 1:      # shadow, softer the higher the ball is
            q = np.stack([x - ball[0], y - ball[1], np.full_like(x, -ball[2])], -1)
            miss = np.sqrt(np.maximum(np.sum(q * q, -1) - (q @ SUN.astype(np.float32)) ** 2, 0))
            img = blend(img, (20, 18, 16), .6 * (1 - close) * np.clip((rad - miss) / (.004 + .06 * ball[2]) + .5, 0, 1) * floor)
        img = np.clip(img, 0, 255).astype(np.uint8)

        pose = np.eye(4); pose[:3, :3] = np.array([R[0], -R[1], -R[2]]).T; pose[:3, 3] = eye
        self.view.cx = cx; self.view.local.matrix = pose; self.view.flag_update()
        if close < 1:
            self.paste(img, self.layers[0], 1 - close)

        # fitted path as a ribbon, measured positions as dots
        T = np.arange(self.dots[0, 0], t, .0015)
        if len(T) > 1 and close < 1:
            P = ball_at(self.b, T)
            near = (P - eye) @ R[2]                           # depth in front of the virtual camera
            uv = pr(P)
            layer = img.copy()
            for i in np.flatnonzero((near[:-1] > .1) & (near[1:] > .1)):
                poly(layer, uv[i:i + 2], BALL, max(2, int(.030 * f / near[i])))
            cv2.addWeighted(layer, .5 * (1 - close), img, 1 - .5 * (1 - close), 0, img)
            if close == 0:
                seen = self.dots[(self.dots[:, 0] < t) & ((self.dots[:, 1:] - eye) @ R[2] > .1)]
                for q in pr(seen[:, 1:]) if len(seen) else ():
                    if abs(q - W / 2).max() < 2 * W:
                        cv2.circle(img, tuple(np.round(q * 16).astype(int)), 16 * 3, (255, 255, 255), -1, cv2.LINE_AA, 4)
        if close < .5:
            top = ball[2] + rad
            low = max(ball[2] - rad, 0)                       # while it is squashed, the ground flattens the ball
            size = np.diag([rad, rad, (top - low) / 2, 1])
            size[:3, 3] = ball[0], ball[1], (top + low) / 2
            self.ball.local.matrix = size @ self.ball_turn
            self.paste(img, self.layers[1], 1 - 2 * close)
        return img, pr


def camera_pictures(o, off, t0, t1):
    """This clip's pictures between two shared-clock times, fitted into a panel. Returns [(time, picture)], scale."""
    w, h = o["lens"]["size"]
    k = min(PANEL[0] / w, PANEL[1] / h) * 1.3                # a little larger: the intro shows them bigger
    out = []
    for t, img in vision.frames(o["clip"], o["fps_override"]):
        if t + off > t1 + .01:
            break
        if t + off >= t0 - .01:
            out.append((t + off, cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)))
    return out, k


def measured_path(obs, r):
    """Ball positions triangulated straight from the sightings, once per frame of the first camera."""
    times = [o["t"] + d + ro * o["uv"][:, 1] / o["lens"]["size"][1] for o, d, ro in zip(obs, r["offsets"], r["readout"])]
    t0, t1 = max(t[0] for t in times), min(t[-1] for t in times)
    T = times[0][(times[0] >= t0) & (times[0] <= t1)]
    T = T[(T > r["b"][2] - .20) & (T < r["b"][2] + .12)]
    T = T[(T < r["b"][2] - .003) | (T > r["b"][2] + .009)]   # the contact itself is too quick to see
    uv = [[np.interp(T, t, o["uv"][:, i]) for i in (0, 1)] for t, o in zip(times, obs)]
    return np.array([[q, *triangulate(r["cams"], [[u[i], v[i]] for u, v in uv])] for i, q in enumerate(T)])


def render(folder, s, obs, r):
    b, line_w = r["b"], s.get("line_width_mm", 50) / 1e3
    tag = "SIMULATED FOOTAGE" if s.get("simulated") else ""
    dots = measured_path(obs, r)
    t0, t1, tb = dots[0, 0], dots[-1, 0], b[2]
    views = [camera_pictures(o, d, t0, t1) for o, d in zip(obs, r["offsets"])]
    sc = Scene(r, line_w, dots)
    col = COLOURS[r["call"]]
    d_mm, e_mm = r["margin_mm"], 1.96 * r["sd_mm"]

    # virtual camera: beside the flight on the out side, sinking towards the bounce, then straight above the mark
    v = b[3:5] / max(np.linalg.norm(b[3:5]), 1e-6)
    side = np.array([-v[1], v[0]]) * (-1 if v[0] > 0 else 1)
    far_eye = np.r_[sc.mark[:2] + 4.0 * side, 1.25]
    low_eye = np.r_[sc.mark[:2] + 1.25 * side, .42]
    span = max(.24, 2.2 * abs(d_mm) / 1e3 + .16)
    look = np.array([sc.mark[0], (sc.mark[1] + np.clip(0, sc.mark[1] - span / 4, sc.mark[1] + span / 4)) / 2, 0])
    top_eye = look + [0, -.04 * span, span * .95 * W / H]

    def camera_view(j, t, w):
        """One phone's picture at shared time t with the ball ringed and the line edge drawn from the fit."""
        pics, k = views[j]
        c, o = r["cams"][j], obs[j]
        tf, pic = min(pics, key=lambda q: abs(q[0] + r["readout"][j] / 2 - t))
        pic = cv2.resize(pic, (w, int(pic.shape[0] * w / pic.shape[1])), interpolation=cv2.INTER_AREA)
        k = w / o["lens"]["size"][0]
        pj = lambda X: project(c["K9"], c["rvec"], c["tvec"], X) * k
        for y in (0, line_w):
            poly(pic, pj(np.column_stack([np.linspace(-.9, .9, 40), np.full(40, y), np.zeros(40)])), (255, 200, 90), 1)
        T = np.arange(t0, t, .003)
        if len(T) > 1:
            poly(pic, pj(ball_at(b, T)), BALL, 2)
        i = np.argmin(np.abs(o["t"] + r["offsets"][j] - tf))
        if abs(o["t"][i] + r["offsets"][j] - tf) < 1e-4:
            cv2.circle(pic, tuple(np.round(o["uv"][i] * k * 16).astype(int)), 16 * 11, (255, 255, 255), 1, cv2.LINE_AA, 4)
        return pic

    def stack(img, t):
        x, y = 24, 24
        for j in range(len(obs)):
            pic = camera_view(j, t, PANEL[0])[:PANEL[1] + 10]
            h, w = pic.shape[:2]
            cv2.rectangle(img, (x - 2, y - 2), (x + w + 1, y + h + 1), (230, 230, 230), -1)
            img[y:y + h, x:x + w] = pic
            y += h + 14

    def names(x, y, dx, dy):
        return [(f"CAM {o['name']}", (x + 12 + j * dx, y + 10 + j * dy), 17, INK, True, "la") for j, o in enumerate(obs)]

    out, vs = vision.writer(f"{folder}/replay.mp4", W, H, OUT_FPS)
    n_fly = int((t1 - t0) * SLOW * OUT_FPS)
    total = int(INTRO * OUT_FPS) + n_fly + int((PUSH + HOLD) * OUT_FPS)
    for i in range(total):
        sec = i / OUT_FPS
        if sec < INTRO:                                       # the raw material
            img = np.empty((H, W, 3), np.uint8); img[:] = SKY
            n = len(obs); w = (W - 24 * (n + 1)) // n
            t = t0 + (t1 - t0) * sec / INTRO
            for j in range(n):
                pic = camera_view(j, t, w)
                y = (H - pic.shape[0]) // 2
                img[y:y + pic.shape[0], 24 + j * (w + 24):24 + j * (w + 24) + w] = pic
            texts(img, names(24, y, w + 24, 0) + [
                (f"{n} cameras, {obs[0]['fps']:.0f} frames a second, lined up on one clock", (24, y - 34), 30, INK, True, "ls"),
                ("The ball is found in each view. Where the sight lines meet gives its path in 3D.", (24, y + pic.shape[0] + 24), 22, DIM, False, "la")])
        else:
            q = sec - INTRO
            t = min(t0 + q / SLOW, t1)
            push = ease((q - n_fly / OUT_FPS) / PUSH)
            u = ease(q / ((tb - t0) * SLOW + .4))
            mid = far_eye + (low_eye - far_eye) * u
            ball = ball_at(b, t)[0]
            aim = (1 - u) * (.65 * ball + .35 * sc.mark) + u * np.r_[sc.mark[:2], .30]   # follow the ball in, settle on the bounce
            eye, aim = mid + (top_eye - mid) * push, aim + (look - aim) * push
            img, pr = sc.draw(eye, aim, W * .63, t, float(np.clip(2 * push - 1, 0, 1)))
            stack(img, t)
            items = names(24, 24, 0, PANEL[1] + 14)
            if push < 1:
                items += [(f"1/{SLOW} speed", (W - 28, 28), 20, DIM, False, "ra"),
                          (f"ball {r['speed_kmh']:.0f} km/h", (W - 28, 56), 20, DIM, False, "ra")]
            if push == 1:                                     # the measurement
                x = sc.mark[0] + span * .36
                edge, rim = pr([[x, 0, 0], [x, d_mm / 1e3, 0]])
                poly(img, np.array([edge, rim]), (40, 40, 40), 5); poly(img, np.array([edge, rim]), INK, 2)
                for p in (edge, rim):
                    poly(img, np.array([p - [14, 0], p + [14, 0]]), (40, 40, 40), 5); poly(img, np.array([p - [14, 0], p + [14, 0]]), INK, 2)
                items += [(f"{abs(d_mm):.0f} mm", (edge[0] + 26, (edge[1] + rim[1]) / 2), 30, (20, 20, 20) if d_mm > 0 else INK, True, "lm"),
                          ("court side", (W - 28, 28), 20, INK, False, "ra"), ("out side", (W - 28, H - 150), 20, INK, False, "ra")]
            if push == 1:
                cv2.rectangle(img, (0, H - 116), (W, H), (26, 22, 20), -1)
                box = 660 if len(r["call"]) > 5 else 300
                cv2.rectangle(img, (0, H - 116), (box, H), col, -1)
                where = "over the line's outer edge" if d_mm > 0 else "outside the line"
                items += [(r["call"], (box / 2, H - 58), 52 if box > 400 else 72, INK if r["call"] != "TOO CLOSE TO CALL" else (25, 25, 25), True, "mm"),
                          (f"Mark {abs(d_mm):.0f} mm {where}", (box + 34, H - 74), 34, INK, True, "lm"),
                          (f"95% range: plus or minus {e_mm:.0f} mm (yellow band)", (box + 34, H - 32), 22, DIM, False, "lm")]
            texts(img, items)
        if tag:
            texts(img, [(tag, (W - 28, H - 24), 16, DIM, True, "rs")])
        f = av.VideoFrame.from_ndarray(img, "bgr24"); f.pts = i
        out.mux(vs.encode(f))
    out.mux(vs.encode(None)); out.close()
    cv2.imwrite(f"{folder}/replay.png", img)
    print(f"  wrote {folder}/replay.mp4, replay.png and report.json")
