"""Mark ground points by hand when the printed markers cannot be read. Run from the Terminal app (opens a window):

    .venv/bin/python click.py clips/mine/A.mp4

Click each point named at the top of the window. Keys:  n = not visible, skip   b = back   s = save   q = quit
The names come from points_mm in session.json, so tape crosses work too: add them there first.
Saves <camera>_points.json next to the clip.
"""
import json
import os
import sys
import cv2
import numpy as np
import vision


def main():
    if len(sys.argv) != 2:
        raise SystemExit("which clip? For example: click.py clips/mine/A.mp4")
    path = sys.argv[1]
    names = list(vision.session(os.path.dirname(path) or ".")["points_mm"])
    _, img = next(vision.frames(path))
    h, w = img.shape[:2]
    k = min(1, 1400 / w)
    pts, i, mouse = {}, 0, [w // 2, h // 2]

    def on_mouse(ev, x, y, *_):
        nonlocal i
        mouse[:] = x / k, y / k
        if ev == cv2.EVENT_LBUTTONDOWN and i < len(names):
            pts[names[i]] = list(mouse); i += 1

    cv2.namedWindow("click"); cv2.setMouseCallback("click", on_mouse)
    while True:
        view = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        for n, p in pts.items():
            q = tuple(int(v * k) for v in p)
            cv2.drawMarker(view, q, (0, 255, 0), cv2.MARKER_CROSS, 14, 1); cv2.putText(view, n, q, 0, .5, (0, 255, 0), 1)
        msg = f"click the centre of point {names[i]}" if i < len(names) else "all done: press s"
        cv2.putText(view, msg, (10, 26), 0, .8, (0, 0, 255), 2)
        # 8x magnifier under the mouse
        mag = cv2.warpAffine(img, np.float32([[8, 0, 120 - mouse[0] * 8], [0, 8, 120 - mouse[1] * 8]]), (240, 240))
        cv2.drawMarker(mag, (120, 120), (0, 0, 255), cv2.MARKER_CROSS, 24, 1)
        view[40:280, 10:250] = mag
        cv2.imshow("click", view)
        key = cv2.waitKey(20) & 255
        if key in (ord("q"), 27):
            return
        if key == ord("n"):
            i = min(i + 1, len(names))
        if key == ord("b") and i:
            i -= 1; pts.pop(names[i], None)
        if key == ord("s"):
            out = os.path.splitext(path)[0] + "_points.json"
            json.dump(pts, open(out, "w"), indent=1)
            print(f"saved {len(pts)} points to {out}")
            return


if __name__ == "__main__":
    main()
