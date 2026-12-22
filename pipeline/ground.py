"""Lines the frames of a handheld film up with each other, and averages the balls away.

    python pipeline/ground.py

Writes, per film: clean.png and late.png (the court without moving balls), and ground.npz with the picture-to-picture
map of every frame to late.png.
"""
import cv2
import numpy as np

from footage import FILMS, WORK, frame, wanted

cv2.setNumThreads(3)


def features(im, sift, blur):
    """Distinct spots on the sunlit ground."""
    g = im[..., 2]
    lit = (cv2.GaussianBlur(g, (0, 0), blur) > 45).astype(np.uint8) * 255
    kp, d = sift.detectAndCompute(cv2.GaussianBlur(g, (0, 0), 1.2) if blur > 6 else g, lit)
    return np.float32([k.pt for k in kp]), d


def line_up(a, b, tol):
    """Homography taking picture a to picture b, and how far off the matched spots are."""
    m = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 4}, {"checks": 48}).knnMatch(a[1], b[1], 2)
    m = [x for x, y in m if x.distance < .75 * y.distance]
    P, Q = a[0][[x.queryIdx for x in m]], b[0][[x.trainIdx for x in m]]
    M, ok = cv2.findHomography(P, Q, cv2.RANSAC, tol, maxIters=5000)
    ok = ok.ravel() > 0
    e = cv2.perspectiveTransform(P[None][:, ok], M)[0] - Q[ok]
    return M, float(np.sqrt((e ** 2).sum(1).mean())), int(ok.sum())


def average(film, ref, a, b, step):
    """Median of a stretch of frames after lining each one up with frame `ref`. Anything that moves disappears."""
    sift = cv2.SIFT_create(6000, contrastThreshold=.015)
    R = frame(film, ref)
    h, w = R.shape[:2]
    fr = features(R, sift, 12)
    stack = []
    for n in range(a, b + 1, step):
        im = frame(film, n)
        stack.append(cv2.warpPerspective(im, line_up(features(im, sift, 12), fr, 1.5)[0], (w, h)))
    stack = np.stack(stack)
    out = np.zeros_like(R)
    for y in range(0, h, 128):
        s = stack[:, y:y + 128].astype(np.float32)
        s[s.sum(-1) == 0] = np.nan
        out[y:y + 128] = np.nan_to_num(np.nanmedian(s, 0)).astype(np.uint8)
    return out


def main():
    half = np.diag([.5, .5, 1])
    for film, f in FILMS.items():
        clean = average(film, *f["clean"], 4)
        late = average(film, *f["late"], 1)
        cv2.imwrite(str(WORK / film / "clean.png"), clean)
        cv2.imwrite(str(WORK / film / "late.png"), late)
        big = cv2.SIFT_create(6000, contrastThreshold=.015)
        X, e, n = line_up(features(clean, big, 12), features(late, big, 12), 2)
        print(film, f"clean to late: {n} spots agree to {e:.2f} px")
        small = lambda im: cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        sift = cv2.SIFT_create(2500, contrastThreshold=.02)
        ref = features(small(late), sift, 6)
        maps, errors = {"clean": X}, []
        for k in sorted(wanted(film)):
            M, e, n = line_up(features(small(frame(film, k)), sift, 6), ref, 1.5)
            maps[str(k)] = np.linalg.inv(half) @ M @ half
            errors.append(2 * e)
        print(film, f"{len(errors)} frames lined up, typical error {np.median(errors):.2f} px, worst {max(errors):.2f} px")
        np.savez(WORK / film / "ground.npz", **maps)


if __name__ == "__main__":
    main()
