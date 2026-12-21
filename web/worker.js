// The heavy work, away from the page. One worker follows the court; the others look for the ball.
import { find, follow, toPicture, WIDE, SINGLE, L } from "./court.js";
import { readFrame, candidates, makeNet } from "./ball.js";
import { GOOD_COURT } from "./rally.js";

let net, pose = null, lastTry = -Infinity, colors = null;

const jobs = {
  start({ weights }) { if (weights) net = makeNet(weights); pose = null; lastTry = -Infinity; colors = null; return {}; },

  /** frames: [{ t, pixels }], of which the first and last only serve as neighbors. */
  ball({ frames, w, h, top }) {
    const scale = Math.min(w, h) / 720, read = frames.map((f) => readFrame(new Uint8ClampedArray(f.pixels), w, h)), found = [];
    for (let i = 1; i < read.length - 1; i++) {
      const list = candidates(read[i - 1], read[i], read[i + 1], 30), score = net(read[i - 1], read[i], read[i + 1], list);
      list.forEach((c, k) => { c.score = score[k]; });
      found.push({ t: frames[i].t, list: list.sort((a, b) => b.score - a.score).slice(0, top).map(({ x, y, length, width, angle, score: s }) => ({ x, y, length, width, angle, score: s })), scale });
    }
    return { found };
  },

  /** Follows the court from picture to picture; searches from scratch when it has none. */
  court({ t, pixels, w, h }) {
    const p = new Uint8ClampedArray(pixels);
    if (pose) { const next = follow(pose, p, w, h); pose = next.score >= GOOD_COURT ? next : null; }
    if (!pose && t - lastTry > .9) { lastTry = t; const got = find(p, w, h); if (got && got.score >= GOOD_COURT) pose = got; }
    if (pose && !colors) colors = paintOf(pose, p, w, h);
    return { pose: pose && { t, H: [...pose.H], k: pose.k, score: pose.score }, colors };
  },

  /** Someone placed the corners by hand: pull them onto the lines if that fits, else keep them as placed. */
  snap({ pose: placed, pixels, w, h }) {
    const p = new Uint8ClampedArray(pixels), near = follow(placed, p, w, h, [12, 8, 5, 3, 2.5]);
    const shift = Math.max(...[[-WIDE, 0], [WIDE, 0], [WIDE, L], [-WIDE, L]].map(([x, y]) => { const a = toPicture(near, x, y, w, h), b = toPicture(placed, x, y, w, h); return Math.hypot(a[0] - b[0], a[1] - b[1]); }));
    const use = near.score >= GOOD_COURT && shift < w / 12 ? near : { ...placed, score: 0 };
    return { pose: { H: [...use.H], k: use.k, score: use.score }, snapped: use === near, colors: paintOf(use, p, w, h) };
  },
};

/** Typical color of the court and of the ground around it, so the replay is played on the same surface. */
function paintOf(q, p, w, h) {
  const typical = (spots) => {
    const seen = spots.map(([x, y]) => toPicture(q, x, y, w, h).map(Math.round)).filter(([x, y]) => x >= 0 && y >= 0 && x < w && y < h).map(([x, y]) => (y * w + x) * 4);
    return seen.length < 5 ? null : [0, 1, 2].map((c) => { const v = seen.map((o) => p[o + c]).sort((a, b) => a - b); return v[v.length >> 1]; });
  };
  const inside = [], outside = [];
  for (let x = -3.5; x <= 3.5; x += .5) if (Math.abs(x) > .2) for (let y = 1; y < 22; y += 1) if (Math.abs(y - 5.5) > .4 && Math.abs(y - L + 5.5) > .4) inside.push([x, y]);
  for (let y = 0; y < 20; y += .5) for (const x of [6.3, 6.8, 7.3]) outside.push([x, y], [-x, y]);
  const a = typical(inside);
  return a && { court: a, around: typical(outside) ?? a };
}

onmessage = ({ data }) => {
  try { postMessage({ id: data.id, ...jobs[data.job](data) }); } catch (e) { postMessage({ id: data.id, error: String(e?.message ?? e) }); }
};
