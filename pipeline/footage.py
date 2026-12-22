"""The two films: download the originals and unpack the frames the measurement uses.

    python pipeline/footage.py
"""
import hashlib
import json
import pathlib
import urllib.request

import av
import cv2

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
BOUNCES = json.loads((ROOT / "pipeline/bounces.json").read_text())

# clean: a stretch with no ball at rest, used for the lines. late: a stretch with balls lying still, used as rulers.
# A sixth resting ball in 5740606 is left out: its shadow runs into a much larger one.
# The reference frame of each stretch is the one its averaged picture is lined up with.
FILMS = {
    "5740599": dict(size=(4096, 2160), clean=(89, 30, 110), late=(286, 280, 292), near="R", far="L",
                    lines={"L": ((500, 1525), (1880, 560)), "R": ((3460, 2120), (3745, 960))},
                    resting=[(3124, 1787, 72)],
                    sha256="9e1c59bc1b43a193b87207e26d8d05bf72780330ab7bbecf9a77f2907cbc65a4"),
    "5740606": dict(size=(2160, 4096), clean=(60, 30, 110), late=(652, 646, 658), near="N", far="F",
                    lines={"N": ((30, 3435), (2130, 2078)), "F": ((20, 1802), (1020, 1490))},
                    resting=[(551, 1604, 50), (1204, 1747, 55), (1844, 2169, 70), (1267, 3178, 100), (2040, 3480, 112)],
                    sha256="1134fdf781f744a6aee73093760d2c65d3a3ba35d2c1c4a09bb9c9a691b92cf7"),
}
PLAY_FPS = 25      # what the file says
REAL_FPS = 50      # how fast it was shot: only then do the falling balls speed up at 9.81 m/s^2


def wanted(film):
    """Every frame some later step reads."""
    f = FILMS[film]
    keep = set()
    for _, a, b in (f["clean"], f["late"]):
        keep.update(range(a, b + 1))
    for b in BOUNCES.values():
        if b["film"] == film:
            for a, z in (b["before"], b["after"], b["clip"]):
                keep.update(range(a, z + 1))
    return keep


def frame(film, n):
    im = cv2.imread(str(WORK / film / f"{n:04d}.jpg"))
    if im is None:
        raise FileNotFoundError(f"frame {n} of {film}: run pipeline/footage.py first")
    return im


def main():
    for film, f in FILMS.items():
        path = WORK / f"{film}.mp4"
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            print("downloading", film)
            ask = urllib.request.Request(f"https://www.pexels.com/download/video/{film}/", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(ask) as r:
                path.write_bytes(r.read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != f["sha256"]:
            raise SystemExit(f"{path} is not the file that was measured. Download the original size by hand from "
                             f"https://www.pexels.com/video/{film}/ and save it there.")
        keep = wanted(film)
        out = WORK / film
        out.mkdir(exist_ok=True)
        with av.open(str(path)) as c:
            c.streams.video[0].codec_context.thread_count = 2
            for n, fr in enumerate(c.decode(video=0)):
                if n > max(keep):
                    break
                if n in keep and not (out / f"{n:04d}.jpg").exists():
                    cv2.imwrite(str(out / f"{n:04d}.jpg"), fr.to_ndarray(format="bgr24"), [1, 97])
        print(film, len(keep), "frames")


if __name__ == "__main__":
    main()
