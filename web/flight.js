// Bounces from one camera. On the court, the place in the picture gives the place on the ground; gravity does the rest.
// z is up, in meters.
import { L, focal } from "./court.js";
import { solve } from "./pixels.js";

const G = 9.81, R = .033, DRAG = .0195;                           // drag per meter: air density * drag coefficient * area / (2 * mass)

/** 3x4 camera matrix from the court matrix: square pixels, the lens looking through the middle of the picture. */
export function camera(H, w, h) {
  const f = focal(H, w, h)[1], M = [0, 1, 2].map((j) => [(H[j] - w / 2 * H[6 + j]) / f, (H[3 + j] - h / 2 * H[6 + j]) / f, H[6 + j]]);
  let s = 2 / (Math.hypot(...M[0]) + Math.hypot(...M[1]));
  if (M[1][2] * 12 + M[2][2] < 0) s = -s;
  const [a, b, t] = M.map((v) => v.map((q) => q * s)), up = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const cols = [a, b, up, t], row = (i, c) => cols.map((v) => (i < 2 ? f * v[i] + c * v[2] : v[2]));
  return { P: [...row(0, w / 2), ...row(1, h / 2), ...row(2, 0)], f };
}
export function project(P, x, y, z) {
  const d = Math.max(P[8] * x + P[9] * y + P[10] * z + P[11], .1);
  return [(P[0] * x + P[1] * y + P[2] * z + P[3]) / d, (P[4] * x + P[5] * y + P[6] * z + P[7]) / d];
}
/** Where a point of the picture is if it is z meters above the court. */
export function ground(P, u, v, z = R) {
  const A = []; for (let i = 0; i < 3; i++) A.push(P[4 * i], P[4 * i + 1], P[4 * i + 2] * z + P[4 * i + 3]);
  const q = solve(A, [u, v, 1], 3);
  return [q[0] / q[2], q[1] / q[2]];
}

/** Places where the path turns sharply. t in seconds; uv in pixels of a picture 720 * scale lines high. */
export function turns(t, uv, scale) {
  const line = (I) => {                                           // straight-line motion through samples I: speed, start
    const m = I.reduce((s, i) => s + t[i], 0) / I.length, d = I.reduce((s, i) => s + (t[i] - m) ** 2, 0);
    return [0, 1].map((c) => { const a = I.reduce((s, i) => s + uv[i][c], 0) / I.length, v = I.reduce((s, i) => s + (t[i] - m) * (uv[i][c] - a), 0) / d; return [v, a - v * m]; });
  };
  const span = (a, b) => Array.from({ length: Math.max(0, b - a) }, (_, i) => a + i), out = [];
  for (let i = 2; i < t.length - 2; i++) {
    let best = null;
    for (const n of [3, 4, 5]) {
      const a = span(Math.max(0, i - n + 1), i + 1), b = span(i + 1, Math.min(t.length, i + 1 + n));
      if (a.length < 2 || b.length < 2 || t[i] - t[a[0]] > .25 || t[b.at(-1)] - t[b[0]] > .25 || t[b[0]] - t[i] > .14) continue;
      const p = line(a), q = line(b), dv = [q[0][0] - p[0][0], q[1][0] - p[1][0]];
      let tc = -(dv[0] * (q[0][1] - p[0][1]) + dv[1] * (q[1][1] - p[1][1])) / Math.max(dv[0] ** 2 + dv[1] ** 2, 1e-9);
      tc = Math.min(t[b[0]] + .012, Math.max(t[i] - .012, tc));
      let e = 0;
      for (const [I, l] of [[a, p], [b, q]]) for (const k of I) for (const c of [0, 1]) e += (t[k] * l[c][0] + l[c][1] - uv[k][c]) ** 2;
      e = Math.sqrt(e / (2 * (a.length + b.length)));
      const size = Math.hypot(...dv) / scale / (1 + e / scale);
      if (!best || size > best.size) best = { size, t: tc, uv: [0, 1].map((c) => (p[c][0] * tc + p[c][1] + q[c][0] * tc + q[c][1]) / 2) };
    }
    if (best) out.push(best);
  }
  const keep = [];
  for (const o of out.sort((p, q) => q.size - p.size)) if (o.size >= 90 && keep.every((k) => Math.abs(k.t - o.t) > .09)) keep.push(o);
  return keep.sort((p, q) => p.t - q.t);
}

/** Position after tau seconds (tau may be negative). */
export function fly([x, y, z], [a, b, c], tau) {
  const s = DRAG * Math.hypot(a, b, c), q = .5 * tau * tau;
  return [x + tau * a - q * s * a, y + tau * b - q * s * b, z + tau * c - q * (s * c + G)];
}
/** Velocity after the bounce from the fitted values: some pace kept, most of the drop turned into rise, a little sideways. */
export const leave = (q) => { const c = Math.cos(q[7]), s = Math.sin(q[7]); return [q[5] * (c * q[2] - s * q[3]), q[5] * (s * q[2] + c * q[3]), -q[6] * q[4]]; };

//              x  y  vx vy vz  pace rise side time
const USUAL = [0, 0, 0, 0, -7, .68, .78, 0, 0], GIVE = [0, 0, 12, 0, 3, .13, .13, .1, .008], NUDGE = [.01, .01, .05, .05, .05, .005, .005, .005, .0005];

/** Best bounce through samples a (before) and b (after) near a turn: { q, cost, cov }. */
function fit(P, t, uv, turn, a, b, sig) {
  const g = ground(P, ...turn.uv), all = [...a, ...b];
  const errors = (q) => {
    const p0 = [q[0], q[1], R], tt = turn.t + q[8], v0 = q.slice(2, 5), v1 = leave(q), r = [];
    all.forEach((i, n) => { const c = project(P, ...fly(p0, n < a.length ? v0 : v1, t[i] - tt)); r.push((c[0] - uv[i][0]) / sig, (c[1] - uv[i][1]) / sig); });
    const c = project(P, ...p0); r.push(.6 * (c[0] - turn.uv[0]) / sig, .6 * (c[1] - turn.uv[1]) / sig);
    r.push((q[2] - USUAL[2]) / GIVE[2]);
    for (let k = 4; k < 9; k++) r.push((q[k] - USUAL[k]) / GIVE[k]);
    r.push((Math.hypot(q[2], q[3]) - 22) / 9);
    return r;
  };
  const size = (r) => r.reduce((s, v) => s + v * v, 0);
  let best = null;
  for (const way of [1, -1]) {                                    // towards the far end or towards the camera
    let q = [...USUAL], lam = 1e-2; q[0] = g[0]; q[1] = g[1]; q[3] = 20 * way;
    let r = errors(q), e = size(r), A;
    for (let round = 0; round < 25; round++) {
      const J = NUDGE.map((d, k) => { const p = [...q]; p[k] += d; return errors(p).map((v, i) => (v - r[i]) / d); });
      A = J.map((u) => J.map((v) => u.reduce((s, x, i) => s + x * v[i], 0)));
      const B = J.map((u) => -u.reduce((s, x, i) => s + x * r[i], 0));
      const step = solve(A.flatMap((row, i) => row.map((v, j) => (i === j ? v + lam * (v + 1e-9) : v))), B, 9);
      if (!step) break;
      const q2 = q.map((v, i) => v + step[i]), r2 = errors(q2), e2 = size(r2);
      if (e2 < e) { const done = e - e2 < 1e-3 * e; q = q2; r = r2; e = e2; lam *= .3; if (done) break; } else lam *= 6;
    }
    if (!best || e < best.cost) best = { q, cost: e, A };
  }
  const inv = Array.from({ length: 2 }, (_, k) => solve(best.A.flat(), Array.from({ length: 9 }, (_, i) => +(i === k)), 9));
  return { q: best.q, cost: best.cost, cov: [inv[0][0], inv[0][1], inv[1][1]] };
}

/** One turn, judged: the best bounce that explains it, and how badly that fits. */
export function judge(P, t, uv, turn, others, scale, sig = 2.5, span = .3) {
  const lo = Math.max(-9, ...others.filter((k) => k.t < turn.t - .05).map((k) => k.t)), hi = Math.min(1e9, ...others.filter((k) => k.t > turn.t + .05).map((k) => k.t)), a = [], b = [];
  t.forEach((v, i) => {
    if (v < turn.t - .004 && v > Math.max(lo + .02, turn.t - span)) a.push(i);
    if (v > turn.t + .004 && v < Math.min(hi - .02, turn.t + span)) b.push(i);
  });
  if (a.length < 2 || b.length < 2) return null;
  const { q, cost, cov } = fit(P, t, uv, turn, a, b, sig * scale), n = a.length + b.length;
  return { t: turn.t + q[8], x: q[0], y: q[1], uv: turn.uv, before: q.slice(2, 5), after: leave(q), q, cost: cost / (n + 3), n, cov };
}
/** Is it a bounce on the court, rather than a hit or a tracking slip? */
export const isBounce = (b) => b.cost < 2 && b.q[4] < -3.5 && Math.abs(b.x) < 9 && b.y > -5 && b.y < L + 5;
