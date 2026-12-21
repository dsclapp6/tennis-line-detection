// The most ball-like path through the candidates of all frames.
export const COST = { gap: 4, turn: 5, miss: 1, restart: 6 };
const clip = (v, a, b) => Math.min(b, Math.max(a, v));

/**
 * t: frame number of each entry; cands: list of candidates per entry, each with a network score; scale: picture height / 720.
 * Returns the chosen candidate (or -1) per entry. Works over pairs of candidates, so the cost can depend on the change of velocity:
 * one sharp turn (a bounce or a hit) costs `turn`, a frame without the ball `miss`, losing the ball and starting again `restart`.
 */
export function track(t, cands, scale = 1) {
  const n = t.length, C = cands.map((l) => l.map((c) => ({ x: c.x / scale, y: c.y / scale, len: c.length / scale, wid: c.width / scale, cos: Math.cos(c.angle), sin: Math.sin(c.angle), own: clip(c.score * .5, -3, 3) })));
  const done = [0], who = [null], pairs = Array.from({ length: n }, () => new Map());   // pairs[j].get(i): best total for "ball at i, then at j"
  for (let j = 0; j < n; j++) {
    done.push(done[j]); who.push(who[j]);
    for (let i = Math.max(0, j - COST.gap); i < j; i++) {
      const A = C[i], B = C[j], dt = t[j] - t[i];
      if (!A.length || !B.length) continue;
      const total = new Float64Array(A.length * B.length), from = new Int32Array(A.length * B.length).fill(-1);
      for (let a = 0; a < A.length; a++) for (let b = 0; b < B.length; b++) {
        const p = A[a], q = B[b], vx = (q.x - p.x) / dt, vy = (q.y - p.y) / dt, sp = Math.hypot(vx, vy);
        const long = clip((q.len - 1.6 * q.wid) / 4, 0, 1), along = Math.abs(vx * q.cos + vy * q.sin) / Math.max(sp, 1e-6);   // a clear streak should point along the motion
        const own = q.own - 1.5 * long * (1 - along) - clip(q.len - 1.2 * sp - 5, 0, 8) * .15 - 1.2 * clip(1.5 - sp, 0, 1.5) - (sp > 75 ? 8 : 0) - COST.miss * (j - i - 1);
        let best = done[i] - COST.restart + p.own + own, ref = -1;   // start here
        for (const [h, S] of pairs[i]) {
          const E = C[h], gap = t[i] - t[h];
          for (let e = 0; e < E.length; e++) {
            const ux = (p.x - E[e].x) / gap, uy = (p.y - E[e].y) / gap, dv = Math.hypot(vx - ux, vy - uy), z = dv / (2 + .18 * Math.hypot(ux, uy));
            const v = S.total[e * A.length + a] - Math.min(z * z / 2, COST.turn + .03 * dv) + own;
            if (v > best) { best = v; ref = h * 1024 + e; }
          }
        }
        total[a * B.length + b] = best; from[a * B.length + b] = ref;
        if (best > done[j + 1]) { done[j + 1] = best; who[j + 1] = [i, j, a, b]; }
      }
      pairs[j].set(i, { total, from });
    }
  }
  const pick = new Array(n).fill(-1);
  for (let cur = who[n]; cur;) {
    const [i, j, a, b] = cur; pick[j] = b; pick[i] = a;
    const ref = pairs[j].get(i).from[a * C[j].length + b];
    cur = ref >= 0 ? [ref >> 10, i, ref & 1023, a] : who[i];
  }
  return pick;
}

/** True when a frame really differs from the one before: converted videos repeat frames. */
export function newFrames() {
  const steps = [];
  return (change) => { const m = steps.length < 5 ? 0 : [...steps].sort((a, b) => a - b)[steps.length >> 1]; const ok = change > .5 * m; if (ok) { steps.push(change); if (steps.length > 60) steps.shift(); } return ok; };
}
