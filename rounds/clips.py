"""Cuts what the page shows from the 4K originals: each round's clip, which stops just after the bounce, and the still of the contact frame.

    ../.venv/bin/python clips.py        (after measure.py and fit.mjs; reads ../web/rounds.json, writes ../web/rounds/)
The clips are 1280 by 720 at 60 frames a second, without sound: a 1920 by 1080 window of the original, two seconds up to four frames after
the bounce. The still is a 480 by 270 window round the ball, enlarged to 1280 by 720.
"""
import json, os
import av, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = f"{HERE}/../web/rounds"
LEAD, TAIL = 120, 4


def main():
    os.makedirs(OUT, exist_ok=True)
    frame = {r["key"]: r["frame"] for r in json.load(open(f"{HERE}/rounds.json"))}
    for r in json.load(open(f"{HERE}/../web/rounds.json")):
        k, f = r["key"], frame[r["key"]]
        (cx, cy), (sx, sy) = r["clip"], r["still"]
        out = av.open(f"{OUT}/{k}.mp4", "w", options={"movflags": "+faststart"})
        st = out.add_stream("libx264", rate=60, options={"crf": "22", "preset": "slow"})
        c = st.codec_context; c.width, c.height, c.pix_fmt = 1280, 720, "yuv420p"
        for i, fr in enumerate(av.open(f"{HERE}/src/{k}.webm").decode(video=0)):
            if i > f + TAIL: break
            if i < f - LEAD: continue
            img = fr.to_ndarray(format="bgr24")
            if i == f: cv2.imwrite(f"{OUT}/{k}.jpg", cv2.resize(img[sy:sy + 270, sx:sx + 480], (1280, 720), interpolation=cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 90])
            pic = cv2.resize(img[cy:cy + 1080, cx:cx + 1920], (1280, 720), interpolation=cv2.INTER_AREA)
            for p in st.encode(av.VideoFrame.from_ndarray(pic, format="bgr24")): out.mux(p)
        for p in st.encode(): out.mux(p)
        out.close()
        print(k, os.path.getsize(f"{OUT}/{k}.mp4") // 1024, "KB", flush=True)


if __name__ == "__main__":
    main()
