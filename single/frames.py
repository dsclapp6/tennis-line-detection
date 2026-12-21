"""Frames of one clip as raw RGBA on standard output, the short side at 720, for score.mjs. Prints nothing else.

    python frames.py <folder of numbered pictures, or a video> [start second] [end second]
"""
import os
import sys
import cv2

cv2.setNumThreads(1)
src, a, b = sys.argv[1], float((sys.argv + [0, 0])[2]), float((sys.argv + [0, 0, 1e9])[3] if len(sys.argv) > 3 else 1e9)


def pictures():
    if os.path.isdir(src):
        for i, f in enumerate(sorted(os.listdir(src))):
            yield i / 30, cv2.imread(f"{src}/{f}")
        return
    v = cv2.VideoCapture(src)
    step, i = max(1, round(v.get(cv2.CAP_PROP_FPS) / 30)), 0
    while v.grab():
        if i % step == 0:
            yield i / v.get(cv2.CAP_PROP_FPS), v.retrieve()[1]
        i += 1


for t, img in pictures():
    if a <= t < b:
        k = 720 / min(img.shape[:2])
        if k != 1:
            img = cv2.resize(img, (round(img.shape[1] * k / 2) * 2, round(img.shape[0] * k / 2) * 2), interpolation=cv2.INTER_AREA)
        sys.stdout.buffer.write(img.shape[1].to_bytes(4, "little") + img.shape[0].to_bytes(4, "little") + cv2.cvtColor(img, cv2.COLOR_BGR2RGBA).tobytes())
