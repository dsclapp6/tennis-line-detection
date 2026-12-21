// Finds a tennis court in one picture: white lines, then the only court-shaped arrangement of them that fits.
// Court frame (meters): x across from the center line, y along from one baseline (0) to the other (23.77).
// A court's pose is { H, k }: a 3x3 matrix from the court to a straight-line picture, and the lens curvature.
import { blur, shrink, sample, solve, mul, median } from "./pixels.js";

export const L = 23.77, SERVE = 5.485, WIDE = 5.485, SINGLE = 4.115, WORK = 960;
const XS = [-WIDE, -SINGLE, 0, SINGLE, WIDE], YS = [0, SERVE, L - SERVE, L];
export const LINES = [[-WIDE, 0, WIDE, 0], [-WIDE, L, WIDE, L], [-SINGLE, SERVE, SINGLE, SERVE], [-SINGLE, L - SERVE, SINGLE, L - SERVE],
  [-WIDE, 0, -WIDE, L], [WIDE, 0, WIDE, L], [-SINGLE, 0, -SINGLE, L], [SINGLE, 0, SINGLE, L], [0, SERVE, 0, L - SERVE]];

export function warp(H, x, y) {
  const z = H[6] * x + H[7] * y + H[8];
  return z > 1e-9 ? [(H[0] * x + H[1] * y + H[2]) / z, (H[3] * x + H[4] * y + H[5]) / z] : [NaN, NaN];
}
export function bend([x, y], k, w, h) {
  const a = x - w / 2, b = y - h / 2, f = 1 + k * (a * a + b * b) / (w * w / 4);
  return [w / 2 + a * f, h / 2 + b * f];
}
export function unbend([x, y], k, w, h) {
  const a = x - w / 2, b = y - h / 2; let u = a, v = b;
  for (let i = 0; i < 8; i++) { const f = 1 + k * (u * u + v * v) / (w * w / 4); u = a / f; v = b / f; }
  return [w / 2 + u, h / 2 + v];
}
/** Court point (meters) to picture point, lens curve included. */
export const toPicture = (pose, x, y, w, h) => bend(warp(pose.H, x, y), pose.k, w, h);

/** Points along every court line, with the line's direction. */
function points(step) {
  const out = [];
  LINES.forEach(([x0, y0, x1, y1], line) => {
    const len = Math.hypot(x1 - x0, y1 - y0), n = Math.floor(len / step);
    for (let i = 0; i < n; i++) { const t = (i + .5) / n; out.push({ x: x0 + t * (x1 - x0), y: y0 + t * (y1 - y0), dx: (x1 - x0) / len, dy: (y1 - y0) / len, line }); }
  });
  return out;
}
const COARSE = points(1), FINE = points(.25);

/** Thin bright stripes: brighter than the picture 5 pixels away on both sides. */
function stripeMap(g, w, h) {
  const b = blur(g, w, h, .8, 3), out = new Float32Array(w * h), n = 5;
  for (let i = 0; i < b.length; i++) b[i] = Math.round(b[i]);
  const ways = [n, n * w, n * w + n, n - n * w];
  for (let y = n + 1; y < h - n - 1; y++) for (let x = n + 1; x < w - n - 1; x++) {
    const o = y * w + x; let best = 0;
    for (const d of ways) { const p = b[o - d], q = b[o + d]; if (Math.abs(p - q) <= 60) best = Math.max(best, b[o] - Math.max(p, q)); }
    out[o] = best;
  }
  return out;
}

/** The pixels that could be line paint: strong stripes in pieces at least 22 pixels long. */
function paint(s, w, h) {
  const hist = new Uint32Array(1024); let max = 0;
  for (const v of s) { hist[v]++; max = Math.max(max, v); }
  let cut = 0, seen = hist[0];
  while (seen <= .94 * (s.length - 1)) seen += hist[++cut];
  cut = Math.max(10, cut);
  const mask = new Uint8Array(w * h), state = new Uint8Array(w * h), stack = [];
  for (let i = 0; i < s.length; i++) state[i] = s[i] > cut ? 1 : 0;
  for (let i = 0; i < s.length; i++) {
    if (state[i] !== 1) continue;
    const piece = [i]; state[i] = 2; stack.push(i);
    let x0 = w, x1 = 0, y0 = h, y1 = 0;
    while (stack.length) {
      const p = stack.pop(), x = p % w, y = (p / w) | 0;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
      for (let dy = -1; dy < 2; dy++) for (let dx = -1; dx < 2; dx++) { const q = p + dy * w + dx; if (state[q] === 1) { state[q] = 2; stack.push(q); piece.push(q); } }
    }
    if (Math.max(x1 - x0, y1 - y0) + 1 >= 22) for (const p of piece) mask[p] = 1;
  }
  return mask;
}

/** Strongest straight lines [nx, ny, c, pixels] with nx*x + ny*y = c. Each line takes its pixels with it, so none is found twice. */
function straight(mask, w, h, most = 40) {
  let P = [];
  for (let i = 0; i < mask.length; i++) if (mask[i]) P.push([i % w, (i / w) | 0]);
  if (P.length < 100) return [];
  const A = 360, D = Math.floor(Math.hypot(h, w)) + 2, N = D + 2, cos = new Float64Array(A), sin = new Float64Array(A), acc = new Int32Array(A * N);
  for (let i = 0; i < A; i++) { cos[i] = Math.cos(i * Math.PI / 360); sin[i] = Math.sin(i * Math.PI / 360); }
  const vote = (Q, by) => { for (const [x, y] of Q) for (let i = 0; i < A; i++) acc[i * N + (((x * cos[i] + y * sin[i] + D) / 2) | 0)] += by; };
  vote(P, 1);
  const out = [];
  for (let round = 0; round < 3 * most && out.length < most; round++) {
    let top = 0, at = 0;
    for (let i = 0; i < A; i++) for (let r = 0; r < N - 1; r++) { const v = acc[i * N + r] + acc[i * N + r + 1]; if (v > top) { top = v; at = i * N + r; } }
    if (top < 40) break;
    const i = (at / N) | 0, c0 = (at % N + 1) * 2 - D; let a = cos[i], b = sin[i], c = c0;
    for (const tol of [4, 2.5]) {                                 // settle on the pixels themselves
      let n = 0, mx = 0, my = 0, xx = 0, xy = 0, yy = 0;
      for (const [x, y] of P) if (Math.abs(x * a + y * b - c) < tol) { n++; mx += x; my += y; xx += x * x; xy += x * y; yy += y * y; }
      if (n < 20) break;
      mx /= n; my /= n; xx = xx / n - mx * mx; xy = xy / n - mx * my; yy = yy / n - my * my;
      const along = Math.atan2(2 * xy, xx - yy) / 2; a = -Math.sin(along); b = Math.cos(along); c = a * mx + b * my;
    }
    const taken = [], left = [];
    for (const p of P) (Math.abs(p[0] * a + p[1] * b - c) < 3.5 || Math.abs(p[0] * cos[i] + p[1] * sin[i] - c0) < 2 ? taken : left).push(p);
    if (taken.length >= 40) out.push([a, b, c, taken.length]);
    vote(taken, -1); P = left;
    if (P.length < 40) break;
  }
  return out;
}

/** Distance from every pixel to the nearest paint (two sweeps). */
function distance(mask, w, h) {
  const d = new Float32Array(w * h), S = .955, X = 1.3693;
  for (let i = 0; i < d.length; i++) d[i] = mask[i] ? 0 : 1e6;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const o = y * w + x; let v = d[o];
    if (x) v = Math.min(v, d[o - 1] + S);
    if (y) { v = Math.min(v, d[o - w] + S); if (x) v = Math.min(v, d[o - w - 1] + X); if (x < w - 1) v = Math.min(v, d[o - w + 1] + X); }
    d[o] = v;
  }
  for (let y = h - 1; y >= 0; y--) for (let x = w - 1; x >= 0; x--) {
    const o = y * w + x; let v = d[o];
    if (x < w - 1) v = Math.min(v, d[o + 1] + S);
    if (y < h - 1) { v = Math.min(v, d[o + w] + S); if (x < w - 1) v = Math.min(v, d[o + w + 1] + X); if (x) v = Math.min(v, d[o + w - 1] + X); }
    d[o] = v;
  }
  return d;
}

/** Matrix taking the unit square (0,0) (1,0) (1,1) (0,1) to four picture points. */
function square([p0, p1, p2, p3]) {
  const sx = p0[0] - p1[0] + p2[0] - p3[0], sy = p0[1] - p1[1] + p2[1] - p3[1];
  const a = p1[0] - p2[0], b = p3[0] - p2[0], c = p1[1] - p2[1], d = p3[1] - p2[1], det = a * d - b * c;
  const g = (sx * d - b * sy) / det, i = (a * sy - sx * c) / det;
  return [p1[0] - p0[0] + g * p1[0], p3[0] - p0[0] + i * p3[0], p0[0], p1[1] - p0[1] + g * p1[1], p3[1] - p0[1] + i * p3[1], p0[1], g, i, 1];
}
/** Pose from four court points and where they are seen: used when someone drags the corners. */
export function fromCorners(corners) {
  const Q = square(corners), H = mul(Q, [1 / (2 * WIDE), 0, .5, 0, 1 / L, 0, 0, 0, 1]);
  return { H, k: 0 };
}

/** Focal length (pixels) the matrix implies for square pixels centered in the picture, worked out two ways. */
export function focal(H, w, h) {
  const a = [H[0] - w / 2 * H[6], H[3] - h / 2 * H[6], H[6]], b = [H[1] - w / 2 * H[7], H[4] - h / 2 * H[7], H[7]];
  return [Math.sqrt(-(a[0] * b[0] + a[1] * b[1]) / (a[2] * b[2])), Math.sqrt((a[0] ** 2 + a[1] ** 2 - b[0] ** 2 - b[1] ** 2) / (b[2] ** 2 - a[2] ** 2))];
}

/** Could a real camera see the court like this? Near end nearer, not mirrored, not tiny, a sane zoom. */
export function plausible(H, w, h) {
  const c = [warp(H, -WIDE, 0), warp(H, WIDE, 0), warp(H, WIDE, L), warp(H, -WIDE, L)];
  let area = 0, x0 = Infinity, x1 = -Infinity;
  for (let i = 0; i < 4; i++) {
    const p = c[i], q = c[(i + 1) % 4];
    if (!Number.isFinite(p[0] + p[1])) return false;
    area -= .5 * (p[0] * q[1] - p[1] * q[0]); x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
  }
  if (!(x1 - x0 < 2.5 * w && area > .04 * w * h)) return false;
  const [f1, f2] = focal(H, w, h);
  return f2 > .45 * w && f2 < 9 * w && (Math.abs(Math.log(f1 / f2)) < .7 || Math.abs(H[6] / H[7]) < .2);
}

/** Share of each visible court line that has white under it, averaged over the lines (longer ones count more). */
function score(H, near, w, h) {
  const n = new Float64Array(9), hit = new Float64Array(9); let inside = 0;
  for (let i = 0; i < COARSE.length; i++) {
    const p = COARSE[i], e = COARSE[Math.min(i + 1, COARSE.length - 1)], z = H[6] * p.x + H[7] * p.y + H[8];
    if (!(z > 1e-9)) continue;
    const x = (H[0] * p.x + H[1] * p.y + H[2]) / z, y = (H[3] * p.x + H[4] * p.y + H[5]) / z;
    if (!(x > 3 && x < w - 4 && y > 3 && y < h - 4)) continue;
    inside++;
    const q = warp(H, e.x, e.y), d = Math.hypot(q[0] - x, q[1] - y);
    if (!(d < 120)) continue;
    n[p.line] += d; hit[p.line] += d * Math.min(1, Math.max(0, 1.7 - near[(y | 0) * w + (x | 0)] / 3));   // full marks within 2 px, none past 5
  }
  let top = 0, wt = 0;
  for (let k = 0; k < 9; k++) if (n[k] > 25) { const g = Math.sqrt(n[k]); top += g * hit[k] / n[k]; wt += g; }
  return wt > 30 ? top / wt * Math.min(1, inside / COARSE.length / .8) : 0;
}

/** Picture point of a court-line point, and the direction across the line there. */
function across(pose, p, w, h) {
  const q = toPicture(pose, p.x, p.y, w, h), e = toPicture(pose, p.x + p.dx * .05, p.y + p.dy * .05, w, h);
  const dx = e[0] - q[0], dy = e[1] - q[1], l = Math.hypot(dx, dy) + 1e-12;
  return [q[0], q[1], -dy / l, dx / l];
}

/** Like score, but asks for a bright stripe running the right way: lighter than the court on both sides of it. */
function stripes(pose, g, w, h) {
  const n = new Float64Array(9), hit = new Float64Array(9), Q = FINE.map((p) => across(pose, p, w, h)); let inside = 0;
  Q.forEach(([x, y, nx, ny], i) => {
    if (!(x > 8 && y > 8 && x < w - 9 && y < h - 9)) return;
    inside++;
    const v = [-6, -5, -4, -1, 0, 1, 4, 5, 6].map((o) => sample(g, w, x + nx * o, y + ny * o));
    const rise = Math.max(v[3], v[4], v[5]) - Math.max(median(v.slice(0, 3)), median(v.slice(6)));
    const e = Q[Math.min(i + 1, Q.length - 1)], d = Math.hypot(e[0] - x, e[1] - y);
    if (d < 60) { n[FINE[i].line] += d; hit[FINE[i].line] += d * Math.min(1, Math.max(0, rise / 12)); }
  });
  let top = 0, wt = 0;
  for (let k = 0; k < 9; k++) if (n[k] > 25) { top += hit[k] / Math.sqrt(n[k]); wt += Math.sqrt(n[k]); }
  return wt > 30 ? top / wt * Math.min(1, inside / Q.length / .8) : 0;
}

/** Slides every visible piece of line sideways onto the brightest stripe nearby, and refits. */
function refine(pose, s, w, h, tol, lens) {
  const X = [], off = [];
  for (let o = -tol; o <= tol + .05; o += .5) off.push(o);
  let usable = 0;
  for (const p of FINE) {
    const [x, y, nx, ny] = across(pose, p, w, h), ex = Math.abs(nx) * tol, ey = Math.abs(ny) * tol;
    if (!(x - ex > 2 && x + ex < w - 3 && y - ey > 2 && y + ey < h - 3)) continue;
    usable++;
    const v = off.map((o) => sample(s, w, x + nx * o, y + ny * o));
    let m = 0;
    for (let i = 1; i < v.length; i++) if (v[i] > v[m]) m = i;
    if (!(v[m] > 10)) continue;
    let a = 0, b = 0;
    for (let i = Math.max(0, m - 3); i <= Math.min(v.length - 1, m + 3); i++) { a += v[i] * off[i]; b += v[i]; }
    X.push([p.x / 12, p.y / 12, nx, ny, x * nx + y * ny + a / Math.max(b, 1e-6)]);
  }
  if (usable < 30 || X.length < 25) return pose;
  let H = mul(pose.H, [12, 0, 0, 0, 12, 0, 0, 0, 1]), k = pose.k;
  H = H.map((v) => v / H[8]);
  const N = lens ? 9 : 8, cx = w / 2, cy = h / 2, W2 = w * w / 4, J = new Float64Array(9);
  for (let round = 0; round < 6; round++) {                       // Gauss-Newton on distance to the stripe, robustly weighted
    const A = new Float64Array(N * N), B = new Float64Array(N);
    for (const [x, y, nx, ny, target] of X) {
      const z = H[6] * x + H[7] * y + H[8], u = (H[0] * x + H[1] * y + H[2]) / z, v = (H[3] * x + H[4] * y + H[5]) / z;
      const ex = u - cx, ey = v - cy, r2 = (ex * ex + ey * ey) / W2, f = 1 + k * r2, en = ex * nx + ey * ny;
      const r = target - ((cx + ex * f) * nx + (cy + ey * f) * ny), wt = 1 / (1 + r * r);
      const mx = nx * f + ex * 2 * k * en / W2, my = ny * f + ey * 2 * k * en / W2, um = (u * mx + v * my) / z;
      J[0] = x * mx / z; J[1] = y * mx / z; J[2] = mx / z; J[3] = x * my / z; J[4] = y * my / z; J[5] = my / z; J[6] = -x * um; J[7] = -y * um; J[8] = en * r2;
      for (let i = 0; i < N; i++) { B[i] += wt * J[i] * r; for (let j = 0; j < N; j++) A[i * N + j] += wt * J[i] * J[j]; }
    }
    if (lens) { A[80] += 1600; B[8] -= 1600 * k; }                // curvature is small: hold it near zero unless the lines say otherwise
    const d = Array.from({ length: N }, (_, i) => 1 / Math.sqrt(A[i * N + i] || 1));
    for (let i = 0; i < N; i++) { B[i] *= d[i]; for (let j = 0; j < N; j++) A[i * N + j] *= d[i] * d[j]; }
    const step = solve(A, B, N);
    if (!step) return pose;
    for (let i = 0; i < 8; i++) H[i] += step[i] * d[i];
    if (lens) k = Math.min(.15, Math.max(-.15, k + step[8] * d[8]));
  }
  return { H: mul(H, [1 / 12, 0, 0, 0, 1 / 12, 0, 0, 0, 1]), k };
}

/** Shrinks a picture to the working size and pulls out what the steps above need. */
function prepare(rgba, w0, h0) {
  const f = WORK / Math.max(w0, h0), w = Math.round(w0 * f), h = Math.round(h0 * f), small = f < 1 ? shrink(rgba, w0, h0, w, h) : rgba;
  const g = new Float32Array(w * h);
  for (let i = 0; i < g.length; i++) g[i] = Math.min(small[4 * i], small[4 * i + 1], small[4 * i + 2]);   // white is bright in every color
  return { w, h, f, g, s: stripeMap(g, w, h) };
}
const scaled = (pose, f) => ({ H: mul([f, 0, 0, 0, f, 0, 0, 0, 1], pose.H), k: pose.k });

/** The court in an RGBA picture: { H, k, score } in the picture's own pixels, or null. */
export function find(rgba, w0, h0) {
  const { w, h, f, g, s } = prepare(rgba, w0, h0), mask = paint(s, w, h), lines = straight(mask, w, h);
  if (lines.length < 4) return null;
  const near = distance(mask, w, h), order = lines.map((l) => ({ l, a: ((Math.atan2(l[0], l[1]) * 180 / Math.PI + 90) % 180 + 180) % 180 - 90 })).sort((p, q) => q.l[3] - p.l[3]);
  const level = order.filter((o) => Math.abs(o.a) < 32).slice(0, 14), steep = order.filter((o) => Math.abs(o.a) > 6).slice(0, 17);
  const meet = (p, q) => { const d = p[0] * q[1] - p[1] * q[0]; return [(p[2] * q[1] - p[1] * q[2]) / d, (p[0] * q[2] - p[2] * q[0]) / d]; };
  const yAt = (l) => (l[2] - l[0] * w / 2) / l[1], quads = [];
  for (let i = 0; i < level.length; i++) for (let j = i + 1; j < level.length; j++) {
    if (Math.abs(level[i].a - level[j].a) > 15) continue;
    let a = level[i].l, b = level[j].l;
    if (yAt(a) < yAt(b)) [a, b] = [b, a];                          // a is the nearer (lower) line
    for (let p = 0; p < steep.length; p++) for (let q = p + 1; q < steep.length; q++) {
      const s1 = steep[p].l, s2 = steep[q].l;
      if (s1 === a || s1 === b || s2 === a || s2 === b) continue;
      let c = [meet(a, s1), meet(a, s2), meet(b, s2), meet(b, s1)];
      if (!c.every(([x, y]) => Math.abs(x - w / 2) <= 3 * w && Math.abs(y - h / 2) <= 3 * w)) continue;
      if (c[0][0] > c[1][0]) c = [c[1], c[0], c[3], c[2]];
      if (c[3][0] > c[2][0] || c[0][1] < c[3][1] + 4 || c[1][1] < c[2][1] + 4) continue;
      quads.push(square(c));
    }
  }
  const pool = [];
  for (let a = 0; a < 4; a++) for (let b = a + 1; b < 4; b++) for (let c = 0; c < 5; c++) for (let d = c + 1; d < 5; d++) {
    const M = [1 / (XS[d] - XS[c]), 0, -XS[c] / (XS[d] - XS[c]), 0, 1 / (YS[b] - YS[a]), -YS[a] / (YS[b] - YS[a]), 0, 0, 1];
    let best = [], seen = 0;
    const keep = () => { pool.push(...best.sort((p, q) => q.v - p.v).slice(0, 3)); best = []; };
    for (const Q of quads) {
      const H = mul(Q, M);
      if (!plausible(H, w, h)) continue;
      const v = score(H, near, w, h);
      if (v > .3) best.push({ v, H });
      if (++seen % 400 === 0) keep();
    }
    keep();
  }
  const tried = []; let top = null;
  for (const { H } of pool.sort((p, q) => q.v - p.v)) {
    const c = [warp(H, -WIDE, 0), warp(H, WIDE, 0), warp(H, SINGLE, L - SERVE), warp(H, -SINGLE, L - SERVE)].flat();
    if (tried.some((o) => c.every((v, i) => Math.abs(v - o[i]) < 12))) continue;   // a near copy of one already tried
    if (tried.length === 12) break;
    tried.push(c);
    let pose = { H, k: 0 };
    for (const [tol, lens] of [[8, false], [5, false], [5, true], [4, true], [3, true], [2.5, true]]) pose = refine(pose, s, w, h, tol, lens);
    if (!plausible(pose.H, w, h)) continue;
    const v = stripes(pose, g, w, h);
    if (!top || v > top.score) top = { ...pose, score: v };
  }
  return top && { ...scaled(top, 1 / f), score: top.score };
}

/** Moves a known court onto a later (or hand-placed) picture. */
export function follow(pose, rgba, w0, h0, tols = [5, 3, 2.5]) {
  const { w, h, f, g, s } = prepare(rgba, w0, h0); let p = scaled(pose, f);
  for (const tol of tols) p = refine(p, s, w, h, tol, true);
  return { ...scaled(p, 1 / f), score: plausible(p.H, w, h) ? stripes(p, g, w, h) : 0 };
}
