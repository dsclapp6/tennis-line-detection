// Small picture and matrix helpers shared by the court finder and the ball finder.

/** Gaussian blur of a w x h plane. radius: how many pixels each way the kernel reaches. */
export function blur(src, w, h, sigma, radius, out = new Float32Array(w * h)) {
  const k = new Float32Array(radius + 1), tmp = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0; i <= radius; i++) { k[i] = Math.exp(-i * i / (2 * sigma * sigma)); sum += i ? 2 * k[i] : k[i]; }
  for (let i = 0; i <= radius; i++) k[i] /= sum;
  const at = (i, n) => (i < 0 ? -i : i >= n ? 2 * n - 2 - i : i);   // mirror at the border
  for (let y = 0; y < h; y++) {
    const o = y * w;
    for (let x = 0; x < w; x++) {
      let v = src[o + x] * k[0];
      if (x >= radius && x < w - radius) for (let i = 1; i <= radius; i++) v += k[i] * (src[o + x - i] + src[o + x + i]);
      else for (let i = 1; i <= radius; i++) v += k[i] * (src[o + at(x - i, w)] + src[o + at(x + i, w)]);
      tmp[o + x] = v;
    }
  }
  for (let y = 0; y < h; y++) {
    const o = y * w;
    for (let x = 0; x < w; x++) out[o + x] = tmp[o + x] * k[0];
    for (let i = 1; i <= radius; i++) {
      const a = at(y - i, h) * w, b = at(y + i, h) * w, ki = k[i];
      for (let x = 0; x < w; x++) out[o + x] += ki * (tmp[a + x] + tmp[b + x]);
    }
  }
  return out;
}

/** RGBA picture shrunk to W x H by averaging the area under each new pixel. */
export function shrink(rgba, w, h, W, H) {
  const spans = (n, N) => Array.from({ length: N }, (_, i) => {
    const a = i * n / N, b = Math.min(n, (i + 1) * n / N), list = [];
    for (let j = Math.floor(a); j < Math.ceil(b - 1e-9); j++) list.push([j, (Math.min(b, j + 1) - Math.max(a, j)) / (b - a)]);
    return list;
  });
  const X = spans(w, W), Y = spans(h, H), row = new Float32Array(W * h * 3), out = new Uint8ClampedArray(W * H * 4).fill(255);
  for (let y = 0; y < h; y++) for (let x = 0; x < W; x++) for (const [j, f] of X[x]) for (let c = 0; c < 3; c++) row[(y * W + x) * 3 + c] += f * rgba[(y * w + j) * 4 + c];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) for (let c = 0; c < 3; c++) {
    let v = 0;
    for (const [j, f] of Y[y]) v += f * row[(j * W + x) * 3 + c];
    out[(y * W + x) * 4 + c] = v;
  }
  return out;
}

/** Value between pixels. */
export function sample(p, w, x, y) {
  const x0 = Math.floor(x), y0 = Math.floor(y), a = x - x0, b = y - y0, o = y0 * w + x0;
  return (p[o] * (1 - a) + p[o + 1] * a) * (1 - b) + (p[o + w] * (1 - a) + p[o + w + 1] * a) * b;
}

/** Solves the n x n system A x = b (A is a flat array; both are overwritten). Returns null if it can't. */
export function solve(A, b, n) {
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r * n + c]) > Math.abs(A[p * n + c])) p = r;
    if (!(Math.abs(A[p * n + c]) > 1e-300)) return null;
    if (p !== c) { for (let k = c; k < n; k++) [A[c * n + k], A[p * n + k]] = [A[p * n + k], A[c * n + k]]; [b[c], b[p]] = [b[p], b[c]]; }
    for (let r = c + 1; r < n; r++) {
      const f = A[r * n + c] / A[c * n + c];
      if (f) { for (let k = c; k < n; k++) A[r * n + k] -= f * A[c * n + k]; b[r] -= f * b[c]; }
    }
  }
  for (let r = n - 1; r >= 0; r--) { for (let k = r + 1; k < n; k++) b[r] -= A[r * n + k] * b[k]; b[r] /= A[r * n + r]; }
  return b;
}

export const mul = (A, B) => { const C = new Float64Array(9); for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) C[i * 3 + j] = A[i * 3] * B[j] + A[i * 3 + 1] * B[3 + j] + A[i * 3 + 2] * B[6 + j]; return C; };

export const median = (a) => { const s = [...a].sort((p, q) => p - q), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
