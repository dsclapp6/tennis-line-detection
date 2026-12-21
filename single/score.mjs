// Runs the website's own code on labeled matches and counts what it gets right. Needs Node 22+ and the project's Python for reading pictures.
//   node single/score.mjs <folder> <clip> <clip>...      <folder>/<clip>/*.jpg and <folder>/<clip>_Label.csv, as in the TrackNet tennis set
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";
import { readFrame, candidates, makeNet } from "../web/ball.js";
import { find, follow, toPicture } from "../web/court.js";
import { track, newFrames } from "../web/track.js";
import { steady, poseAt, readRally, GOOD_COURT } from "../web/rally.js";
import { ground } from "../web/flight.js";

/**
 * Where the hand marks put a bounce, in the picture. The ball moves up to 0.8 m between two frames, so the mark on the bounce's own frame is
 * too coarse: this follows the 3 marks before and the 3 after in straight lines to where they come closest.
 */
export function meet(rows, i) {
  const mark = (k) => (rows[k]?.[2] && rows[k][1] !== "0" ? [k, +rows[k][2], +rows[k][3]] : null);
  const line = (p) => { const m = (p[0][0] + p[2][0]) / 2; return [1, 2].map((c) => { const v = (p[2][c] - p[0][c]) / (p[2][0] - p[0][0]); return [(p[0][c] + p[1][c] + p[2][c]) / 3 - v * m, v]; }); };
  let best = null;
  for (const s of [i - 1, i]) {                                   // the bounce can lie just before or just after its frame
    const a = [s - 2, s - 1, s].map(mark), b = [s + 1, s + 2, s + 3].map(mark);
    if ([...a, ...b].includes(null)) continue;
    const p = line(a), q = line(b), d = [0, 1].map((c) => p[c][0] - q[c][0]), v = [0, 1].map((c) => q[c][1] - p[c][1]), T = (d[0] * v[0] + d[1] * v[1]) / (v[0] ** 2 + v[1] ** 2);
    const off = [[a, p], [b, q]].reduce((e, [pts, l]) => e + pts.reduce((x, k) => x + (l[0][0] + l[0][1] * k[0] - k[1]) ** 2 + (l[1][0] + l[1][1] * k[0] - k[2]) ** 2, 0), 0);
    if (Math.abs(T - s - .5) < 1 && (!best || off < best.off)) best = { off, uv: [0, 1].map((c) => p[c][0] + p[c][1] * T) };
  }
  return best?.uv;
}

const here = fileURLToPath(new URL(".", import.meta.url));

async function* frames(path) {
  const p = spawn(`${here}../.venv/bin/python`, [`${here}frames.py`, path], { stdio: ["ignore", "pipe", "inherit"] }); let buf = [], have = 0;
  for await (const part of p.stdout) {
    buf.push(part); have += part.length;
    for (;;) {
      if (have < 8) break;
      if (buf[0].length < 8) buf = [Buffer.concat(buf)];
      const w = buf[0].readUInt32LE(0), h = buf[0].readUInt32LE(4), n = 8 + w * h * 4;
      if (have < n) break;
      const all = Buffer.concat(buf); yield { w, h, rgba: new Uint8ClampedArray(all.subarray(8, n)) }; buf = [all.subarray(n)]; have -= n;
    }
  }
}

/** The same steps, in the same order, as web/reader.js and web/worker.js. */
export async function read(path, net) {
  const fresh = newFrames(), poses = [], found = []; let held = [], past = null, pose = null, lastLook = -1, lastTry = -1e9, i = -1, w, h;
  for await (const f of frames(path)) {
    i++; ({ w, h } = f); const t = i / 30, p = f.rgba; let change = 0;
    if (past) for (let k = 1; k < p.length; k += 388) change += Math.abs(p[k] - past[k]);
    if (past && !fresh(change)) continue;
    past = p; held.push({ i, t, f: readFrame(p, w, h) });
    if (t - lastLook > .24) {
      lastLook = t;
      if (pose) { const n = follow(pose, p, w, h); pose = n.score >= GOOD_COURT ? n : null; }
      if (!pose && t - lastTry > .9) { lastTry = t; const g = find(p, w, h); if (g && g.score >= GOOD_COURT) pose = g; }
      if (pose) poses.push({ t, H: [...pose.H], k: pose.k, score: pose.score });
    }
    if (held.length === 3) {
      const [a, b, c] = held, list = candidates(a.f, b.f, c.f, 30), s = net(a.f, b.f, c.f, list); list.forEach((o, k) => { o.score = s[k]; });
      found.push({ i: b.i, t: b.t, list: list.sort((x, y) => y.score - x.score).slice(0, 12) }); held = held.slice(1);
    }
  }
  return { w, h, poses, found };
}

function marks(name, folder, { w, h, poses, found }) {
  const rows = fs.readFileSync(`${folder}/${name}_Label.csv`, "utf8").trim().split(/\r?\n/).slice(1).map((r) => r.split(",")), pick = track(found.map((f) => f.i), found.map((f) => f.list), Math.min(w, h) / 720);
  const r = { name, right: 0, wrong: 0, missed: 0, frames: found.length, court: poses.length, bounces: 0, hit: 0, extra: 0, off: [], held: 0, late: [] }, t = [], uv = [];
  found.forEach((f, j) => {
    const q = rows[f.i], c = f.list[pick[j]], real = q && (q[1] === "1" || q[1] === "2") && q[2];
    if (c) { t.push(f.t); uv.push([c.x, c.y]); (real && Math.hypot(c.x - q[2], c.y - q[3]) < 7 + c.length / 2) ? r.right++ : r.wrong++; } else if (real) r.missed++;
  });
  const real = rows.map((q, i) => [i, q]).filter(([, q]) => q[4] === "2"), still = steady(poses, w, h), out = still.length ? readRally(t, uv, still, w, h).bounces : [], used = new Set();
  r.bounces = real.length; r.unseen = real.filter(([i]) => !poseAt(still, i / 30)).length;
  for (const b of out) {
    const m = real.find(([i]) => Math.abs(i / 30 - b.t) < .1 && !used.has(i));
    if (!m) { r.extra++; continue; }
    used.add(m[0]); r.hit++; r.late.push(b.t - m[0] / 30);
    const uv = meet(rows, m[0]);
    if (!uv) continue;
    const g = ground(b.P, ...uv), dx = g[0] - b.x, dy = g[1] - b.y;             // the hand-marked ball, put on the same court
    r.off.push(Math.hypot(dx, dy)); r.held += Math.abs(dx) <= b.ex && Math.abs(dy) <= b.ey;
  }
  return r;
}

if (isMainThread && process.argv[1] !== fileURLToPath(import.meta.url)) {
  // imported by check.mjs: nothing to run
} else if (isMainThread) {
  const [folder, ...names] = process.argv.slice(2), save = process.env.SAVE, all = []; let next = 0;
  await Promise.all(Array.from({ length: 4 }, () => new Promise((done, no) => {
    const w = new Worker(new URL(import.meta.url), { workerData: { folder, save } }), give = () => (next < names.length ? w.postMessage(names[next++]) : (w.terminate(), done()));
    w.on("message", (r) => { all.push(r); console.log(`${r.name}: ball right ${r.right} wrong ${r.wrong} missed ${r.missed}, bounces ${r.hit} of ${r.bounces}, extra ${r.extra}${r.unseen ? `, ${r.unseen} without a court` : ""}`); give(); }); w.on("error", no); give();
  })));
  const sum = (k) => all.reduce((a, r) => a + r[k], 0), off = all.flatMap((r) => r.off).sort((a, b) => a - b), at = (q) => off[Math.floor(q * (off.length - 1))]?.toFixed(2), pc = (a, b) => `${(100 * a / b).toFixed(0)}%`;
  console.log(`\n${all.length} clips, ${sum("frames")} frames
ball: ${pc(sum("right"), sum("right") + sum("wrong"))} of picks right, found in ${pc(sum("right"), sum("right") + sum("wrong") + sum("missed"))} of frames that show it
bounces: ${sum("hit")} of ${sum("bounces")} found, ${sum("extra")} reported that weren't there, ${sum("unseen")} of the real ones had no court
landing spot against the hand marks (${off.length} bounces marked well enough): median ${at(.5)} m, 95% within ${at(.95)} m, inside the stated range ${pc(sum("held"), off.length)}`);
} else {
  const raw = fs.readFileSync(`${here}../web/net.bin`), net = makeNet(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length)), { folder, save } = workerData;
  parentPort.on("message", async (name) => {
    const file = save && `${save}/${name}.json`; let seen;
    if (file && fs.existsSync(file)) seen = JSON.parse(fs.readFileSync(file)); else { seen = await read(`${folder}/${name}`, net); if (file) fs.writeFileSync(file, JSON.stringify(seen)); }
    parentPort.postMessage(marks(name, folder, seen));
  });
}
