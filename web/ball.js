// Ball candidates: small things that are brighter than the same spot just before and just after. Then a tiny network says which look like a ball.
// Pictures are RGBA, about 720 lines high.
import { blur } from "./pixels.js";

/** What later steps need from one frame, worked out once. */
export function readFrame(rgba, w, h) {
  const n = w * h, plane = [0, 1, 2].map(() => new Float32Array(n)), gray = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const r = plane[0][i] = rgba[4 * i], g = plane[1][i] = rgba[4 * i + 1], b = plane[2][i] = rgba[4 * i + 2];
    gray[i] = Math.round(.299 * r + .587 * g + .114 * b);
  }
  const soft = plane.map((p) => { const o = new Uint8Array(n), f = blur(p, w, h, .8, 3); for (let i = 0; i < n; i++) o[i] = f[i] + .5; return o; });
  return { w, h, rgba, gray, soft };
}

/** Up to 2 * top candidates { x, y, strength, length, width, angle }, strongest first. */
export function candidates(prev, cur, next, top) {
  const { w, h } = cur, n = w * h, d = new Float32Array(n);
  for (let c = 0; c < 3; c++) {
    const a = prev.soft[c], b = cur.soft[c], e = next.soft[c], half = c === 2;   // yellow-green ball: blue counts half
    for (let i = 0; i < n; i++) { const v = b[i] - Math.max(a[i], e[i]); if (v > 0) d[i] += half ? v >> 1 : v; }
  }
  for (let i = 0; i < n; i++) d[i] /= 2.5;
  const s = blur(d, w, h, 1.6, 7), W4 = w >> 2, H4 = h >> 2, quarter = new Float32Array(W4 * H4);
  for (let y = 0; y < 4 * H4; y++) for (let x = 0; x < 4 * W4; x++) quarter[(y >> 2) * W4 + (x >> 2)] += d[y * w + x] / 16;
  const far = blur(quarter, W4, H4, 2.25, 9), peaks = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const v = s[y * w + x];
    if (!(v > 3)) continue;
    let ok = true;
    for (let v1 = Math.max(0, y - 5); ok && v1 <= Math.min(h - 1, y + 5); v1++) for (let u = Math.max(0, x - 5); u <= Math.min(w - 1, x + 5); u++) if (s[v1 * w + u] > v) { ok = false; break; }
    // a ball is alone; a moving player is not
    if (ok) peaks.push([x, y, v - 2.5 * far[Math.min(y >> 2, H4 - 1) * W4 + Math.min(x >> 2, W4 - 1)]]);
  }
  return peaks.sort((p, q) => q[2] - p[2]).slice(0, 2 * top).map((p) => measure(d, w, h, p)).filter((c) => c.width < 8 && c.length < 45);
}

/** Middle, length, width and direction of the bright spot around a peak. */
function measure(d, w, h, [X, Y, strength]) {
  let top = 0;
  for (let y = Math.max(0, Y - 1); y <= Math.min(h - 1, Y + 1); y++) for (let x = Math.max(0, X - 1); x <= Math.min(w - 1, X + 1); x++) top = Math.max(top, d[y * w + x]);
  const on = (x, y) => Math.abs(x - X) <= 12 && Math.abs(y - Y) <= 12 && x >= 0 && y >= 0 && x < w && y < h && d[y * w + x] > .4 * top;
  if (!on(X, Y)) return { x: X, y: Y, strength, length: 1, width: 1, angle: 0 };
  const seen = new Set([Y * w + X]), stack = [[X, Y]], px = [];
  while (stack.length) {
    const [x, y] = stack.pop(); px.push([x, y, d[y * w + x]]);
    for (let v = y - 1; v <= y + 1; v++) for (let u = x - 1; u <= x + 1; u++) if (!seen.has(v * w + u) && on(u, v)) { seen.add(v * w + u); stack.push([u, v]); }
  }
  let n = 0, n2 = 0, mx = 0, my = 0, xx = 0, xy = 0, yy = 0;
  for (const [x, y, v] of px) { n += v; n2 += v * v; mx += v * x; my += v * y; }
  mx /= n; my /= n;
  for (const [x, y, v] of px) { xx += v * (x - mx) ** 2; xy += v * (x - mx) * (y - my); yy += v * (y - my) ** 2; }
  if (px.length > 2) { const f = n - n2 / n; xx /= f; xy /= f; yy /= f; } else { xx = yy = .1; xy = 0; }
  const mid = (xx + yy) / 2, r = Math.hypot((xx - yy) / 2, xy);
  return { x: mx, y: my, strength, length: Math.sqrt(12 * Math.max(mid + r, .08)), width: Math.sqrt(12 * Math.max(mid - r, .08)), angle: r ? Math.atan2(2 * xy, xx - yy) / 2 : Math.PI / 2 };
}

/** 32 x 32 patches round each candidate, five layers: blue, green, red now, gray before, gray after. Light level removed. */
function patch(prev, cur, next, c, out) {
  const { w, h } = cur, cx = even(c.x), cy = even(c.y), mean = new Float64Array(5);
  for (let j = 0; j < 32; j++) {
    const y = Math.min(h - 1, Math.max(0, cy + j - 16));
    for (let i = 0; i < 32; i++) {
      const o = y * w + Math.min(w - 1, Math.max(0, cx + i - 16)), p = j * 32 + i;
      const v = [cur.rgba[4 * o + 2], cur.rgba[4 * o + 1], cur.rgba[4 * o], prev.gray[o], next.gray[o]];
      for (let k = 0; k < 5; k++) { out[k * 1024 + p] = v[k] / 255; mean[k] += v[k] / 255 / 1024; }
    }
  }
  for (let k = 0; k < 5; k++) for (let p = 0; p < 1024; p++) out[k * 1024 + p] = (out[k * 1024 + p] - mean[k]) * 4;
}
const even = (v) => { const r = Math.round(v); return Math.abs(v % 1) === .5 && r % 2 ? r - 1 : r; };   // rounds halves the way NumPy does

/** The network: three convolutions and two dense layers. weights is the ArrayBuffer of net.bin. */
export function makeNet(weights) {
  const size = new Uint16Array(weights, 0, 4), [a, b, c, f] = size, q = new Int8Array(weights, 48), scale = new Float32Array(weights, 8, 10);
  let at = 0, part = 0;
  const take = (n) => { const o = new Float32Array(n), s = scale[part++]; for (let i = 0; i < n; i++) o[i] = q[at++] * s; return o; };
  const bias = (n) => { const o = new Float32Array(n), v = new DataView(weights, 48 + at), s = scale[part++]; for (let i = 0; i < n; i++) o[i] = v.getInt16(2 * i, true) * s; at += 2 * n; return o; };
  const layer = (nin, nout, k) => ({ nin, nout, w: take(nin * nout * k), b: bias(nout) });
  const c1 = layer(5, a, 9), c2 = layer(a, b, 9), c3 = layer(b, c, 9), f1 = layer(c * 64, f, 1), f2 = layer(f, 1, 1);
  const conv = (x, n, { nin, nout, w, b: bs }, stride) => {
    const m = n / stride, out = new Float32Array(nout * m * m);
    for (let o = 0; o < nout; o++) {
      const base = o * m * m; out.fill(bs[o], base, base + m * m);
      for (let i = 0; i < nin; i++) for (let v = 0; v < 3; v++) for (let u = 0; u < 3; u++) {
        const g = w[((o * nin + i) * 3 + v) * 3 + u];
        for (let y = v === 0 ? 1 : 0; y < m && y * stride + v - 1 < n; y++) {
          const row = (i * n + y * stride + v - 1) * n + u - 1, to = base + y * m;
          for (let p = u === 0 ? 1 : 0; p < m && p * stride + u - 1 < n; p++) out[to + p] += g * x[row + p * stride];
        }
      }
      for (let p = base; p < base + m * m; p++) if (out[p] < 0) out[p] = 0;
    }
    return out;
  };
  const dense = (x, { nin, nout, w, b: bs }) => { const o = new Float32Array(nout); for (let i = 0; i < nout; i++) { let v = bs[i]; for (let j = 0; j < nin; j++) v += w[i * nin + j] * x[j]; o[i] = v; } return o; };
  const input = new Float32Array(5 * 1024);
  /** How ball-like each candidate is: above 0 means more likely a ball than not. */
  return (prev, cur, next, list) => list.map((cand) => {
    patch(prev, cur, next, cand, input);
    const x = dense(conv(conv(conv(input, 32, c1, 1), 32, c2, 2), 16, c3, 2), f1);
    for (let i = 0; i < x.length; i++) if (x[i] < 0) x[i] = 0;
    return dense(x, f2)[0];
  });
}
