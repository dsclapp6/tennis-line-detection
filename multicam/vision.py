"""Everything that reads pixels or sound: lens calibration, ground markers, flash/clap, ball tracking."""
import json
import os
from contextlib import contextmanager
from fractions import Fraction
import av
import cv2
import numpy as np
from board import BOARD, GROUND
from model import K_dist, project, undistort


@contextmanager
def opened(path):
    """A video to read, or one plain sentence about why it can't be read."""
    if not os.path.exists(path):
        raise SystemExit(f"{path}: no such file")
    try:
        with av.open(path) as c:
            if not c.streams.video:
                raise SystemExit(f"{path}: there is no picture in this file")
            yield c
    except av.FFmpegError:
        raise SystemExit(f"{path}: this video can't be read. It is damaged or not a video; copy it from the phone again.") from None


def load(path):
    if not os.path.exists(path):
        raise SystemExit(f"{path}: no such file")
    try:
        return json.load(open(path))
    except ValueError as e:
        raise SystemExit(f"{path}: not valid JSON ({e})") from None


def session(folder):
    """session.json, checked: call.py and click.py can't do anything without the measured points."""
    if not os.path.isdir(folder):
        raise SystemExit(f"{folder}: no such folder")
    path = f"{folder}/session.json"
    s = load(path)
    points = s.get("points_mm") if isinstance(s, dict) else None
    if not isinstance(points, dict) or len(points) < 4:
        raise SystemExit(f"{path}: needs points_mm with at least 4 measured points. See docs/filming.md.")
    for name, p in points.items():
        if not isinstance(p, list) or len(p) not in (2, 3) or not all(type(v) in (int, float) and np.isfinite(v) for v in p):
            raise SystemExit(f"{path}: point {name} must be two numbers in millimeters, like [1200, -350]")
    return s


def frames(path, fps=None):
    """Yield (seconds, BGR frame). fps overrides the file's timestamps (slow motion saved as a slowed-down file)."""
    with opened(path) as c:
        c.streams.video[0].thread_type = "AUTO"
        for i, f in enumerate(c.decode(video=0)):
            yield (i / fps if fps else float(f.pts * f.time_base)), f.to_ndarray(format="bgr24")


def writer(path, w, h, fps, bitrate=None):
    """Open an H.264 file for writing. With a bitrate, uses the Mac's hardware encoder if there is one.
    Returns (container, video stream)."""
    o = av.open(path, "w", options={"movflags": "faststart"})
    codec = "libx264" if bitrate is None or "h264_videotoolbox" not in av.codecs_available else "h264_videotoolbox"
    v = o.add_stream(codec, rate=Fraction(fps))
    v.cctx.width, v.cctx.height, v.cctx.pix_fmt = w, h, "yuv420p"
    if bitrate:
        v.cctx.bit_rate = bitrate
    else:
        v.cctx.options = {"preset": "veryfast", "crf": "20"}
    return o, v


def lens(path, want=40):
    """Lens from a clip of the ChArUco board. Returns K9, its standard deviations, reprojection RMS (px), size."""
    det = cv2.aruco.CharucoDetector(BOARD)
    views, size = [], None
    with opened(path) as c:
        n = c.streams.video[0].frames or 600
    for i, (_, img) in enumerate(frames(path)):
        if i % max(1, n // 80):
            continue
        size = img.shape[1::-1]
        ch, ids, _, _ = det.detectBoard(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        if ids is None or len(ids) < 12:
            continue
        obj, pix = BOARD.matchImagePoints(ch, ids)
        if np.linalg.matrix_rank(obj[:, 0, :2] - obj[0, 0, :2]) == 2:
            views.append((obj, pix))
    if len(views) < 10:
        raise SystemExit(f"{path}: the lens board was readable in only {len(views)} sampled frames (need 10). "
                         "Film it closer, slower and in better light.")
    views = views[::max(1, len(views) // want)]
    flags = cv2.CALIB_FIX_ASPECT_RATIO | cv2.CALIB_FIX_K3 | cv2.CALIB_USE_INTRINSIC_GUESS
    K0 = np.array([[.8 * max(size), 0, size[0] / 2], [0, .8 * max(size), size[1] / 2], [0, 0, 1.0]])
    for _ in range(2):   # second pass without the blurriest views
        rms, K, dist, _, _, sd, _, per = cv2.calibrateCameraExtended(*map(list, zip(*views)), size, K0.copy(), None, flags=flags)
        views = [v for v, e in zip(views, per.ravel()) if e < 2 * np.median(per)]
    if rms > 1.0:
        raise SystemExit(f"{path}: lens calibration is poor ({rms:.2f} px error, want under 1). Is the board flat? Is zoom fixed?")
    pts = np.vstack([v[1][:, 0] for v in views])
    cover = np.mean(np.histogram2d(pts[:, 0], pts[:, 1], (6, 4), ((0, size[0]), (0, size[1])))[0] > 0)
    if cover < .6:
        print(f"  warning: {path}: the board covered only {cover:.0%} of the picture; the edges are guesswork")
    s = sd.ravel()
    return dict(K9=[K[0, 0], K[0, 2], K[1, 2], *dist.ravel()[:4].tolist()],
                sd=[max(s[0], s[1]), s[2], s[3], s[4], s[5]], rms=rms, size=list(size))


def load_lens(stem):
    """Use <cam>_lens.json if it is newer than the lens clip, else calibrate and save it."""
    js, clip = f"{stem}_lens.json", find_clip(f"{stem}_lens")
    if os.path.exists(js) and (not clip or os.path.getmtime(js) >= os.path.getmtime(clip)):
        return load(js)
    if not clip:
        raise SystemExit(f"{stem}: no lens clip ({os.path.basename(stem)}_lens.mp4/.mov) and no saved lens json")
    out = lens(clip)
    json.dump(out, open(js, "w"))
    return out


def find_clip(stem):
    for ext in (".mp4", ".mov", ".MP4", ".MOV", ".m4v", ".M4V"):
        if os.path.exists(stem + ext):
            return stem + ext


def ground_points(bg, k, stem, names):
    """Pixel position of each ground marker centre, plus any hand-clicked points from <cam>_points.json."""
    p = cv2.aruco.DetectorParameters()
    p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_CONTOUR   # 0.10 px error against 0.24 for SUBPIX on slanted markers
    p.adaptiveThreshWinSizeMax = 53
    gray = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY)
    corners, ids, _ = cv2.aruco.ArucoDetector(GROUND, p).detectMarkers(gray)
    found = {}
    K, dist = K_dist(k)
    for c, i in zip(corners, [] if ids is None else ids.ravel()):
        if str(i) not in names:
            continue
        c = c.reshape(4, 2)
        # where the diagonals cross is the true centre even in a slanted view, once the lens is undone
        a, b, cc, d = undistort(k, c)
        m = np.linalg.solve(np.column_stack([cc - a, b - d]), b - a)[0]
        x = a + m * (cc - a)
        found[str(i)] = project(k, np.zeros(3), np.zeros(3), np.array([[*x, 1.0]]))[0]
    if os.path.exists(f"{stem}_points.json"):
        found.update({n: np.array(v, float) for n, v in load(f"{stem}_points.json").items() if n in names})
    return found


def pose(k, world, pix):
    """Camera position from >= 4 flat ground points. Two poses can fit a plane; keep the better one above ground."""
    K = np.eye(3)
    n, rv, tv, err = cv2.solvePnPGeneric(world, undistort(k, pix).reshape(-1, 1, 2), K, None, flags=cv2.SOLVEPNP_IPPE)
    for r, t in zip(rv, tv):
        r, t = cv2.solvePnPRefineLM(world, undistort(k, pix).reshape(-1, 1, 2), K, None, r, t)
        if (-cv2.Rodrigues(r)[0].T @ t)[2, 0] > 0:
            return r.ravel(), t.ravel()
    raise SystemExit("camera pose came out below the ground: check the marker positions in session.json (x right, y into court)")


def scan(path, fps):
    """First pass: the empty-scene background, per-frame brightness, frame times."""
    with opened(path) as c:
        listed = c.streams.video[0].frames
        n = listed or 1000
    keep, ts, small = [], [], []
    with opened(path) as c:
        c.streams.video[0].thread_type = "AUTO"
        for i, f in enumerate(c.decode(video=0)):
            ts.append(i / fps if fps else float(f.pts * f.time_base))
            small.append(f.reformat(width=80, height=80, format="gray").to_ndarray().astype(np.float32))
            if i % max(1, n // 25) == 0:
                keep.append(f.to_ndarray(format="bgr24"))
    if len(ts) < max(2, .9 * listed):
        raise SystemExit(f"{path}: this video is damaged. It lists {listed} frames and only {len(ts)} can be read; copy it from the phone again.")
    bg = np.empty_like(keep[0])
    for y in range(0, len(bg), 120):      # in strips, to stay in cache and memory
        bg[y:y + 120] = np.median(np.stack([k[y:y + 120] for k in keep]), 0)
    return bg, np.array(ts), np.array(small)


def flash_time(ts, small):
    """When the torch came on, to a fraction of a frame: how bright the onset frames are says how much of
    them was lit. Returns None if there is no clear flash."""
    dt = np.median(np.diff(ts))
    base = np.median(small, 0)
    b = np.median(small - base, axis=(1, 2)) / max(base.mean(), 1)
    step = b[4:] - b[:-4]                        # rise over 4 frames; mains flicker largely cancels
    noise = 1.48 * np.median(np.abs(step)) + 1e-4
    if len(step) == 0 or step.max() < max(.04, 6 * noise):
        return None
    k = int(np.argmax(step > .6 * step.max()))   # first onset
    dark, peak = b[max(0, k - 8):k + 1].mean(), np.median(b[k + 4:k + 8])
    frac = np.clip((b[k + 1:k + 5] - dark) / (peak - dark), 0, 1)
    return ts[k + 1] + np.sum(1 - frac) * dt


def clap_time(path):
    """Time of the loudest sharp sound: first moment it passes a quarter of its peak."""
    with opened(path) as c:
        if not c.streams.audio:
            return None
        rate, t0, parts = c.streams.audio[0].rate, None, []
        for f in c.decode(audio=0):
            t0 = float(f.pts * f.time_base) if t0 is None else t0
            a = f.to_ndarray().astype(np.float32)
            parts.append(a.mean(0) if f.format.is_planar else a.reshape(-1, len(f.layout.channels)).mean(1))
    if not parts:
        return None
    x = np.abs(np.diff(np.concatenate(parts)))
    k = int(np.argmax(x))
    if x[k] < 12 * np.median(x) + 1e-9:
        return None
    lo = max(0, k - int(.01 * rate))
    return t0 + (lo + int(np.argmax(x[lo:k + 1] > x[k] / 4))) / rate


def ball_cover(img, bg, yellowness):
    """How much of each pixel is ball, 0 to 1, whatever the lighting on the ball.
    Each pixel is (1 - cover) * background + light * ball colour. With three colour channels both unknowns can be
    solved for, so the sunny side of the ball does not pull its centre, and shadows (cover without light) drop out."""
    core = yellowness > .6 * yellowness.max()
    if yellowness.max() < 30 or core.sum() < 4:
        return None
    ball = img[core].mean(0)
    d = img - bg
    gg, bb, gb = (bg * bg).sum(2), ball @ ball, bg @ ball
    dg, db = (d * bg).sum(2), d @ ball
    det = gg * bb - gb * gb + 1e-3 * gg * bb + 1
    cover, light = (db * gb - dg * bb) / det, (db * gg - dg * gb) / det
    a = np.clip(np.minimum(cover, light / .3), 0, 1)
    a[a < .15] = 0
    return a if a.sum() > 8 else None


def ball_candidates(path, fps, bg):
    """Second pass: every moving yellow blob. Yellowness = min(R, G) - B, which shadows and grey objects lack.
    Returns a list of (t, [[u, v, area], ...])."""
    yellow = lambda im: cv2.subtract(cv2.min(im[..., 1], im[..., 2]), im[..., 0])
    ybg = cv2.add(cv2.dilate(yellow(bg), np.ones((3, 3), np.uint8)), 22)
    out = []
    for t, img in frames(path, fps):
        y = yellow(img)
        n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.compare(y, ybg, cv2.CMP_GT), connectivity=8)
        blobs = []
        for x, yy, w, h, area in stats[1:]:
            if area < 12 or w > 300 or h > 300 or x < 4 or yy < 4 or x + w > y.shape[1] - 4 or yy + h > y.shape[0] - 4:
                continue
            x0, y0 = x - 4, yy - 4
            box = np.s_[y0:yy + h + 4, x0:x + w + 4]
            a = ball_cover(img[box].astype(np.float32), bg[box].astype(np.float32), y[box])
            if a is None:
                continue
            gy, gx = np.mgrid[box]
            blobs.append([float((gx * a).sum() / a.sum()), float((gy * a).sum() / a.sum()), float(a.sum())])
        out.append((t, blobs))
    return out


GAP, TURN = 4, 3.0   # frames the ball may go missing; what one sharp turn (the bounce) costs


def track(cands, min_len=10):
    """The longest smooth path of a moving blob: t, uv arrays.

    Looks at every pair of blobs a few frames apart, so there is no limit on speed. Moving on at the same velocity is
    free, a small change costs a little and a sharp turn costs TURN. Each step earns up to 1 for moving, so a path that
    jumps between unrelated blobs loses, and so does anything that stands still."""
    best, came, top = {}, {}, (0.0, None)          # best[i, a, j, b]: worth of the path whose last two blobs are a in i, b in j
    ending = [[[] for _ in blobs] for _, blobs in cands]
    for j, (_, blobs) in enumerate(cands):
        for i in range(max(0, j - GAP), j):
            for a, p in enumerate(cands[i][1]):
                for b, q in enumerate(blobs):
                    if not .3 < q[2] / p[2] < 3.3:
                        continue
                    v = np.subtract(q[:2], p[:2]) / (j - i)
                    speed = np.hypot(*v)
                    gain = min(speed, 20) / 20 - .3 * (j - i - 1)
                    worth, prev = gain, None
                    for h, c in ending[i][a]:
                        u = np.subtract(p[:2], cands[h][1][c][:2]) / (i - h)
                        bend = np.hypot(*(v - u)) / (3 + .1 * np.hypot(*u))
                        w = best[h, c, i, a] + gain - min(bend ** 2 / 2, TURN)
                        if w > worth:
                            worth, prev = w, (h, c, i, a)
                    best[i, a, j, b], came[i, a, j, b] = worth, prev
                    ending[j][b].append((i, a))
                    if worth > top[0]:
                        top = worth, (i, a, j, b)
    path, key = [], top[1]
    while key:
        path.append(key[2:]); first = key[:2]; key = came[key]
    path = [first, *path[::-1]] if path else []
    if len(path) < min_len:
        raise ValueError("no moving yellow ball found")
    return np.array([cands[i][0] for i, _ in path]), np.array([cands[i][1][a][:2] for i, a in path])
