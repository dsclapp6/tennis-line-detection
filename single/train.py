"""Trains web/net.bin, the small network that tells the ball from other small bright things.

    python train.py cut <RacketVision tennis folder> <TrackNet folder>      pictures round every suspect, one file per clip, into patches/
    python train.py fit                                                     trains on them and writes ../web/net.bin

Needs PyTorch besides the project's own packages. Both data sets are for research and are not included. TrackNet frames are
expected as <folder>/game1_Clip1/0000.jpg with <folder>/game1_Clip1_Label.csv. Games 6 to 10 and RacketVision's test clips are never opened.
"""
import csv
import glob
import json
import os
import sys
import cv2
import numpy as np
from ball import candidates, distinct

R = 16


def patches(before, now, after, c):
    """32x32 round each suspect: color now, gray just before and just after."""
    pics = [cv2.copyMakeBorder(i, R, R, R, R, cv2.BORDER_REPLICATE) for i in (now, cv2.cvtColor(before, cv2.COLOR_BGR2GRAY), cv2.cvtColor(after, cv2.COLOR_BGR2GRAY))]
    out = np.empty((len(c), 2 * R, 2 * R, 5), np.uint8)
    for o, (x, y) in zip(out, np.round(c[:, :2]).astype(int)):
        for part, pic in zip((slice(0, 3), 3, 4), pics):
            o[:, :, part] = pic[y:y + 2 * R, x:x + 2 * R]
    return out


def racketvision(base, name):
    """Yields before, now, after, where the ball is (or None), about 30 a second."""
    match, clip = name.split("_")
    lab = {int(r["Frame"]): (int(r["Visibility"]), float(r["X"]), float(r["Y"])) for r in csv.DictReader(open(f"{base}/all/{match}/csv/{clip}_ball.csv"))}
    v = cv2.VideoCapture(f"{base}/videos/{name}.mp4")
    st, k, buf, i = max(1, round(v.get(cv2.CAP_PROP_FPS) / 30)), 720 / v.get(cv2.CAP_PROP_FRAME_HEIGHT), {}, 0
    need = {a + d for a in lab for d in (-st, 0, st)}
    while v.grab():
        if i in need:
            buf[i] = cv2.resize(v.retrieve()[1], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            a = i - st
            if a in lab and a in buf and a - st in buf and min(cv2.absdiff(buf[a], buf[a + d]).mean() for d in (-st, st)) > .15:     # not a repeated frame
                yield buf[a - st], buf[a], buf[i], (lab[a][1] * k, lab[a][2] * k) if lab[a][0] else None
            buf = {o: p for o, p in buf.items() if o >= i - 2 * st}
        i += 1


def tracknet(base, name):
    rows = list(csv.reader(open(f"{base}/{name}_Label.csv", encoding="utf-8-sig")))[1:]
    pics = [cv2.imread(f"{base}/{name}/{r[0]}") for r in rows]
    keep = distinct(pics)
    for a, i, b in list(zip(keep, keep[1:], keep[2:]))[::2]:
        yield pics[a], pics[i], pics[b], (float(rows[i][2]), float(rows[i][3])) if rows[i][1] != "0" and rows[i][2] else None


def cut(racket, track):
    os.makedirs("patches", exist_ok=True)
    info = lambda part: ["_".join(q) for q in json.load(open(f"{racket}/info/{part}.json"))]
    jobs = [("train", n, racketvision, racket) for n in info("train")[::2]] + [("val", n, racketvision, racket) for n in info("val")]
    jobs += [("tn", os.path.basename(d), tracknet, track) for d in sorted(glob.glob(f"{track}/game[1-5]_Clip*")) if os.path.isdir(d)]
    for kind, name, read, base in jobs:
        rng, X, Y = np.random.default_rng(0), [], []
        for before, now, after, ball in read(base, name):
            c = candidates(before, now, after, 30)
            if not len(c):
                continue
            e = np.hypot(c[:, 0] - ball[0], c[:, 1] - ball[1]) if ball else np.full(len(c), 1e3)
            yes, no = np.nonzero(e < 6 + c[:, 3] / 2)[0][:1], np.nonzero(e > 14 + c[:, 3])[0]
            no = np.r_[no[:6], rng.permutation(no[6:])[:6]]
            X.append(patches(before, now, after, c[np.r_[yes, no].astype(int)]))
            Y += [1] * len(yes) + [0] * len(no)
        np.savez(f"patches/{kind}_{name}.npz", x=np.concatenate(X), y=np.array(Y, np.uint8))
        print(kind, name, len(Y), flush=True)


def pack(z, out):
    """8-bit weights and 16-bit biases, one scale each. Layout: 4 sizes (uint16), 10 scales (float32), then weights and biases per layer."""
    scales, body = [], b""
    for layer in ("c1", "c2", "c3", "f1", "f2"):
        for part, top, kind in (("weight", 127, "i1"), ("bias", 32767, "<i2")):
            v = z[f"{layer}.{part}"]
            scales.append(np.abs(v).max() / top)
            body += np.round(v / scales[-1]).astype(kind).tobytes()
    sizes = [len(z[f"{layer}.weight"]) for layer in ("c1", "c2", "c3", "f1")]
    open(out, "wb").write(np.array(sizes, "<u2").tobytes() + np.array(scales, "<f4").tobytes() + body)


def fit():
    import torch
    from torch import nn
    import torch.nn.functional as F

    class Net(nn.Module):
        def __init__(self, a=16, b=24, c=32):
            super().__init__()
            self.c1, self.c2, self.c3 = nn.Conv2d(5, a, 3, padding=1), nn.Conv2d(a, b, 3, 2, 1), nn.Conv2d(b, c, 3, 2, 1)
            self.f1, self.f2 = nn.Linear(c * 64, 32), nn.Linear(32, 1)

        def forward(self, x):
            for layer in (self.c1, self.c2, self.c3):
                x = F.relu(layer(x))
            return self.f2(F.dropout(F.relu(self.f1(x.flatten(1))), .3, self.training))[:, 0]

    def prep(x):                                          # light level removed, so sun and shade look alike
        x = x.permute(0, 3, 1, 2).float() / 255
        return (x - x.mean((2, 3), keepdim=True)) * 4

    torch.manual_seed(0)
    dev, g = "mps" if torch.backends.mps.is_available() else "cpu", np.random.default_rng(0)
    files = sorted(glob.glob("patches/*.npz"))
    data = [np.load(f) for f in files]
    x, y = torch.from_numpy(np.concatenate([d["x"] for d in data])), torch.from_numpy(np.concatenate([d["y"] for d in data])).float()
    part = np.concatenate([np.full(len(d["y"]), 1 if "/val_" in f else 2 if "game5" in f else 0) for f, d in zip(files, data)])     # 0 trains; 1 and 2 only check
    train, m, size, rounds = np.nonzero(part == 0)[0], Net().to(dev), 512, 12
    steps = len(train) // size
    opt = torch.optim.AdamW(m.parameters(), 2e-3, weight_decay=1e-3)
    rate = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, total_steps=rounds * steps)
    for e in range(rounds):
        m.train()
        order = g.permutation(train)
        for i in range(steps):
            k = order[i * size:(i + 1) * size]
            b, t = x[k].to(dev), y[k].to(dev)
            if g.random() < .5:
                b = b.flip(2)
            if g.random() < .5:
                b = b[..., [0, 1, 2, 4, 3]]               # time reversed
            b = torch.roll(prep(b), tuple(g.integers(-2, 3, 2)), (2, 3)) * (.7 + .6 * torch.rand(len(b), 1, 1, 1, device=dev)) * (1 + .15 * (torch.rand(len(b), 5, 1, 1, device=dev) - .5))
            loss = F.binary_cross_entropy_with_logits(m(b), t, pos_weight=torch.tensor(3., device=dev))
            opt.zero_grad()
            loss.backward()
            opt.step()
            rate.step()
        m.eval()
        for which, name in ((1, "RacketVision val"), (2, "TrackNet game 5")):
            v = np.nonzero(part == which)[0]
            with torch.no_grad():
                q = torch.cat([m(prep(x[v[i:i + 4096]].to(dev))).cpu() for i in range(0, len(v), 4096)]).numpy()
            ball = y[v].numpy() > 0
            print(f"round {e + 1}, {name}: keeps {np.mean(q[ball] > np.quantile(q[~ball], .99)):.1%} of balls while letting 1% of the rest through", flush=True)
    pack({k: v.cpu().numpy() for k, v in m.state_dict().items()}, "../web/net.bin")


if __name__ == "__main__":
    cut(*sys.argv[2:]) if sys.argv[1] == "cut" else fit()
