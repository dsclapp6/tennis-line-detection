// From tracked ball positions and court poses to bounces, calls and a 3D path. No picture access here, so it can rerun when someone moves the court.
import { L, WIDE, SINGLE, warp, bend, unbend, plausible } from "./court.js";
import { mul } from "./pixels.js";
import { camera, project, ground, turns, judge, isBounce, fly } from "./flight.js";

const CORNERS = [[-WIDE, 0], [WIDE, 0], [SINGLE, L - 5.485], [-SINGLE, L - 5.485]], MARK = .03, COURT_ERROR = .7, SPREAD = 3.8;   // meters; pixels at 720 lines; 1.96 would be 95% if the fit knew all its errors, hand-marked matches say about twice that
export const GOOD_COURT = .7;

const invert = (m) => {
  const [a, b, c, d, e, f, g, h, i] = m, A = e * i - f * h, B = f * g - d * i, C = d * h - e * g, D = a * A + b * B + c * C;
  return [A, c * h - b * i, b * f - c * e, B, a * i - c * g, c * d - a * f, C, b * g - a * h, a * e - b * d].map((v) => v / D);
};

/** Poses in time order. If the camera never moves, every pose becomes the single steadiest one. */
export function steady(poses, w, h) {
  const good = poses.filter((p) => p.H && p.score >= GOOD_COURT && plausible(p.H, w, h));
  if (good.length < 2) return good;
  const spots = good.map((p) => CORNERS.flatMap(([x, y]) => bend(warp(p.H, x, y), p.k, w, h))), mid = spots[0].map((_, i) => { const s = spots.map((v) => v[i]).sort((a, b) => a - b); return s[s.length >> 1]; });
  const off = spots.map((s) => Math.max(...s.map((v, i) => Math.abs(v - mid[i])))), sorted = [...off].sort((a, b) => a - b);
  if (sorted[Math.floor(.9 * (sorted.length - 1))] > 4 * Math.min(w, h) / 720) return good;
  const best = good[off.indexOf(sorted[0])];
  return good.map((p) => ({ ...best, t: p.t }));
}

/** Pose nearest in time, or null when the court wasn't in view. */
export function poseAt(poses, t, reach = .6) {
  let best = null;
  for (const p of poses) if (!best || Math.abs(p.t - t) < Math.abs(best.t - t)) best = p;
  return best && Math.abs(best.t - t) <= reach ? best : null;
}

/** Meters inside (+) or outside (-) the outer edge of the lines, and how sure that is (95%). */
export function margin(b, doubles) {
  const half = doubles ? WIDE : SINGLE, sides = [[half - Math.abs(b.x), b.ex], [Math.min(b.y, L - b.y), b.ey]];
  const [gap, error] = sides.reduce((a, s) => (s[0] - s[1] < a[0] - a[1] ? s : a));
  return { gap: gap + MARK, error, call: gap + MARK > error ? "IN" : gap + MARK < -error ? "OUT" : "TOO CLOSE" };
}

/** How far off a judged bounce may be (95%): how loosely the ball's path pins the spot down, plus how far off the court lines may be. */
export function spread(b, P, scale, court = COURT_ERROR) {
  const c = project(P, b.x, b.y, .033), gx = ground(P, c[0] + 1, c[1]), gy = ground(P, c[0], c[1] + 1), e = (court * scale) ** 2;
  const vx = b.cov[0] + e * ((gx[0] - b.x) ** 2 + (gy[0] - b.x) ** 2), vy = b.cov[2] + e * ((gx[1] - b.y) ** 2 + (gy[1] - b.y) ** 2);
  return { ex: SPREAD * Math.sqrt(vx), ey: SPREAD * Math.sqrt(vy) };
}

/** t in seconds and uv in picture pixels for every frame where the ball was found; poses from steady(). */
export function readRally(t, uv, poses, w, h) {
  const scale = Math.min(w, h) / 720, flat = [], T = [];
  t.forEach((time, i) => {                                        // undo the lens curve, and remember which pose each point belongs to
    const pose = poseAt(poses, time);
    if (pose) { T.push(time); flat.push({ p: unbend(uv[i], pose.k, w, h), pose }); }
  });
  if (T.length < 6) return { bounces: [], path: [] };
  const events = [], cache = new Map();
  /** All points as the camera stood at one moment: if it only turned or zoomed, one matrix does it. */
  const seenFrom = (ref) => {
    if (!cache.has(ref.H)) {
      const back = new Map();
      cache.set(ref.H, { P: camera(ref.H, w, h).P, uv: flat.map(({ p, pose }) => { if (pose.H === ref.H) return p; if (!back.has(pose.H)) back.set(pose.H, mul(ref.H, invert(pose.H))); return warp(back.get(pose.H), ...p); }) });
    }
    return cache.get(ref.H);
  };
  const all = turns(T, flat.map((f) => f.p), scale);
  for (const turn of all) {
    const ref = poseAt(poses, turn.t), { P, uv: seen } = seenFrom(ref);
    const here = turns(T, seen, scale).reduce((a, o) => (!a || Math.abs(o.t - turn.t) < Math.abs(a.t - turn.t) ? o : a), null);
    if (!here || Math.abs(here.t - turn.t) > .05) continue;
    const b = judge(P, T, seen, here, all, scale);
    if (!b) continue;
    events.push({ t: b.t, size: here.size, bounce: isBounce(b), b, P, seen });
  }
  possible(events);
  const bounces = events.filter((e) => e.bounce).map(({ b, P, seen }) => ({ t: b.t, x: b.x, y: b.y, ...spread(b, P, scale), before: b.before, after: b.after, speed: Math.hypot(...b.before) * 3.6, P, seen }));
  return { bounces, path: flights(T, bounces, events) };
}

/**
 * Keeps the best set of bounces that can happen in one rally. Two bounces close in time need a hit between them, and the ball must come back
 * the other way. Without this, a player's hit near the camera can pass for a steep bounce.
 */
export function possible(events) {
  const list = events.filter((e) => e.bounce), best = [], worth = ({ b }) => 2.2 - b.cost - .25 * Math.max(0, -b.q[4] - 8);
  const agree = (a, b) => b.t - a.t > 1.6 || (a.b.q[3] * b.b.q[3] < 0 && events.some((e) => e.t > a.t && e.t < b.t));
  list.forEach((e, j) => {
    const before = best.filter((o, i) => i < j && agree(list[i], e)).reduce((a, o) => (o.sum > (a?.sum ?? 0) ? o : a), null);
    best.push({ e, before, sum: worth(e) + (before?.sum ?? 0) });
  });
  const kept = new Set();
  for (let o = best.reduce((a, b) => (b.sum > (a?.sum ?? 0) ? b : a), null); o; o = o.before) kept.add(o.e);
  for (const e of list) e.bounce = kept.has(e);
}

/** The ball's way in 3D on both sides of every bounce: gravity and drag, fitted to where the camera saw it. */
function flights(T, bounces, events) {
  const path = [];
  bounces.forEach((b, n) => {
    // the flight ends at the hit: the sharpest turn before the next bounce
    const hit = (from, to) => events.filter((e) => !e.bounce && e.t > from + .05 && e.t < to - .05).reduce((a, e) => (!a || e.size > a.size ? e : a), null)?.t;
    const last = bounces[n - 1]?.t, next = bounces[n + 1]?.t;
    const from = hit(last ?? b.t - 1.6, b.t) ?? (last === undefined ? b.t - 1.6 : (last + b.t) / 2), to = hit(b.t, next ?? b.t + 1.6) ?? (next === undefined ? b.t + 1.6 : (next + b.t) / 2);
    for (const [way, v0, stop] of [[-1, b.before, Math.max(from, b.t - 1.6)], [1, b.after, Math.min(to, b.t + 1.6)]]) {
      const I = []; T.forEach((t, i) => { if ((t - b.t) * way > .004 && (stop - t) * way >= -.01) I.push(i); });
      const v = fitArc(b, v0, I.map((i) => [T[i] - b.t, b.seen[i]])), end = I.length ? T[way < 0 ? I[0] : I.at(-1)] : b.t, arc = [];
      for (let t = 0; t <= Math.abs(end - b.t) + 1e-6; t += .02) arc.push({ t: b.t + way * t, ...place([b.x, b.y, .033], v, way * t) });
      const under = arc.findIndex((p, i) => i > 2 && p.z < 0);     // it can't go below the court: stop there
      const part = under > 0 ? arc.slice(0, under) : arc;
      path.push({ bounce: n, points: way < 0 ? part.reverse() : part });
    }
    delete b.seen;
  });
  // where one flight ends and the next begins between the same two bounces, close the gap gradually: that's the hit
  for (let i = 1; i + 1 < path.length; i += 2) {
    const a = path[i].points, c = path[i + 1].points;
    if (a.length < 2 || c.length < 2) continue;
    const p = a.at(-1), q = c[0];
    if (q.t - p.t > .4 || q.t < p.t - .1) continue;
    const half = ["x", "y", "z"].map((k) => (q[k] - p[k]) / 2);
    a.forEach((o, j) => { const f = (j / (a.length - 1)) ** 2; o.x += half[0] * f; o.y += half[1] * f; o.z = Math.max(0, o.z + half[2] * f); });
    c.forEach((o, j) => { const f = (1 - j / (c.length - 1)) ** 2; o.x -= half[0] * f; o.y -= half[1] * f; o.z = Math.max(0, o.z - half[2] * f); });
  }
  return path;
}

/** Position after tau seconds, in short steps so drag stays right over a long flight. */
function place(p, v, tau) {
  const n = Math.max(1, Math.ceil(Math.abs(tau) / .05)), dt = tau / n;
  for (let i = 0; i < n; i++) {
    const q = fly(p, v, dt), s = .0195 * Math.hypot(...v);
    v = [v[0] - dt * s * v[0], v[1] - dt * s * v[1], v[2] - dt * (s * v[2] + 9.81)]; p = q;
  }
  return { x: p[0], y: p[1], z: p[2] };
}

/** Starting velocity that best explains the sightings [seconds from the bounce, picture point]. */
function fitArc(b, v0, seen) {
  if (seen.length < 4) return v0;
  const p0 = [b.x, b.y, .033], errors = (v) => {
    const r = v.map((x, i) => (x - v0[i]) / 4);
    for (const [tau, uv] of seen) { const q = place(p0, v, tau), c = project(b.P, q.x, q.y, q.z); for (const k of [0, 1]) { const e = (c[k] - uv[k]) / 4; r.push(e / Math.sqrt(1 + e * e / 9)); } }
    return r;
  };
  const size = (r) => r.reduce((s, x) => s + x * x, 0);
  let v = [...v0], r = errors(v), e = size(r), lam = .01;
  for (let round = 0; round < 15; round++) {
    const J = [0, 1, 2].map((k) => { const u = [...v]; u[k] += .02; return errors(u).map((x, i) => (x - r[i]) / .02); });
    const A = J.map((a, i) => J.map((c, j) => a.reduce((s, x, n) => s + x * c[n], 0) * (i === j ? 1 + lam : 1))).flat(), inv = invert(A), g = J.map((a) => -a.reduce((s, x, n) => s + x * r[n], 0));
    const u = v.map((x, i) => x + inv[3 * i] * g[0] + inv[3 * i + 1] * g[1] + inv[3 * i + 2] * g[2]), r2 = errors(u), e2 = size(r2);
    if (e2 < e) { const done = e - e2 < 1e-3 * e; v = u; r = r2; e = e2; lam *= .3; if (done) break; } else lam *= 6;
  }
  return v;
}
