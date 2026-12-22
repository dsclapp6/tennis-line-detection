// The website's own flight fit on the points measure.py found, and the call it gives. Writes web/rounds.json for the page.
//   node rounds/fit.mjs
import fs from "node:fs";
import { camera, turns, judge, project } from "../web/flight.js";
import { spread } from "../web/rally.js";
import { L, SERVE } from "../web/court.js";

const here = new URL(".", import.meta.url), rounds = JSON.parse(fs.readFileSync(new URL("rounds.json", here))), out = [];
const r3 = (v) => Math.round(v * 1000) / 1000, MARK = .03;                                  // as in rally.js: the squashed ball reaches 3 cm past its middle
const EDGE = { "far service line": L - SERVE, "far baseline": L };                         // the outer edge of the deciding line, meters from the near baseline
const COURT = 1;                                                                           // pixels of 4K: the lines fit to about a quarter of that
/** Where the clip and the still are cut from the 4K frame, and what is drawn on the still, in its own pixels (1280 by 720). */
function cuts(m, P, b, s) {
  const [u, v] = m.uv[m.frames.indexOf(m.bounce_frame)], box = (w, h, up) => [Math.round(Math.min(m.w - w, Math.max(0, u - w / 2))), Math.round(Math.min(m.h - h, Math.max(0, v - h * up)))];
  const clip = box(1920, 1080, .62), still = box(480, 270, .5), k = 1280 / 480, px = (x, y) => project(P, x, y, 0).map((q, i) => Math.round((q - still[i]) * k * 10) / 10);
  const ring = Array.from({ length: 48 }, (_, i) => px(b.x + s.ex * Math.cos(i / 48 * 2 * Math.PI), b.y + s.ey * Math.sin(i / 48 * 2 * Math.PI)));
  return { clip, still, ring, mark: px(b.x, b.y) };
}
for (const r of rounds) {
  const m = JSON.parse(fs.readFileSync(new URL(`work/${r.key}.json`, here))), scale = m.h / 720, { P } = camera(m.H, m.w, m.h);
  const t = m.t.map((v) => v - m.t0), near = turns(t, m.uv, scale).reduce((a, o) => (!a || Math.abs(o.t) < Math.abs(a.t) ? o : a), null);
  if (!near || Math.abs(near.t) > .05) throw new Error(`${r.key}: no turn at the bounce`);
  // the fit's own scatter sets how much each point is trusted: careful 4K marks sit far closer than the website's usual 2.5 px at 720
  const first = judge(P, t, m.uv, near, [], scale), b = judge(P, t, m.uv, near, [], scale, Math.max(.2, 2.5 * Math.sqrt(first.cost)));
  const s = spread(b, P, scale, COURT / scale), gap = EDGE[r.line] - b.y + MARK, v = { gap, error: s.ey, call: gap > s.ey ? "IN" : gap < -s.ey ? "OUT" : "TOO CLOSE" };
  console.log(r.key, r.truth, "ours", v.call, `${(v.gap * 100).toFixed(1)} cm ± ${(v.error * 100).toFixed(1)}`, "fit cost", b.cost.toFixed(2), "points", b.n, "court px", m.court.median.toFixed(2));
  out.push({ key: r.key, number: r.number, line: r.line, truth: r.truth, proof: r.proof, gap: r3(v.gap), error: r3(v.error), call: v.call, speed: Math.round(Math.hypot(...b.before) * 3.6),
    bounce: { x: r3(b.x), y: r3(b.y), ex: r3(s.ex), ey: r3(s.ey), before: b.before.map(r3), after: b.after.map(r3) }, ...cuts(m, P, b, s) });
}
fs.writeFileSync(new URL("../web/rounds.json", here), JSON.stringify(out, null, 1));
