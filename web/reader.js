// Takes a clip apart frame by frame and hands the frames to the workers. No page in here.
import { track, newFrames } from "./track.js";
import { steady } from "./rally.js";

export const LIMIT = 20, SIDE = 720, RATE = 30;                      // seconds per run; picture's short side; frames per second
const phone = matchMedia("(pointer: coarse)").matches;
let weights = null;
const within = (promise, ms, instead) => Promise.race([promise, new Promise((r) => setTimeout(r, ms, instead))]);
export const event = (target, good, bad = "error") => new Promise((ok, no) => {
  const done = (f) => (e) => { target.removeEventListener(good, yes); target.removeEventListener(bad, fail); f(e); }, yes = done(ok), fail = done(() => no(new Error("video")));
  target.addEventListener(good, yes); target.addEventListener(bad, fail);
});


/** A worker that answers each job with a promise. */
export function hire() {
  const w = new Worker("./worker.js", { type: "module" }), open = new Map(); let id = 0;
  const fail = (why) => { for (const { no } of open.values()) no(new Error(why)); open.clear(); };
  w.onmessage = ({ data }) => { const j = open.get(data.id); open.delete(data.id); if (j) data.error ? j.no(new Error(data.error)) : j.ok(data); };
  w.onerror = (e) => { e.preventDefault(); fail(e.message || "worker"); };
  return { ask: (job, give = {}, move = []) => new Promise((ok, no) => { open.set(++id, { ok, no }); w.postMessage({ id, job, ...give }, move); }), fire: () => { w.terminate(); fail("stopped"); } };
}

/** Frame times round one moment, learned by playing slowly. Missed frames are filled in. */
async function gridOf(film, from) {
  const seen = []; let on = true; const note = (_, m) => { if (!on) return; seen.push(m.mediaTime); film.requestVideoFrameCallback(note); };
  film.requestVideoFrameCallback(note); film.playbackRate = .25; await film.play();
  for (let i = 0; i < 60 && (seen.length < 16 || film.currentTime < from + .5); i++) await new Promise((r) => setTimeout(r, 100));
  on = false; film.pause(); film.playbackRate = 1;
  const t = [...new Set(seen.slice(1, -1).map((v) => Math.round(v * 1e5) / 1e5))].sort((a, b) => a - b), gaps = t.slice(1).map((v, i) => v - t[i]).filter((g) => g > 1 / 245);
  if (gaps.length < 3) return Array.from({ length: 12 }, (_, i) => from + i / RATE);
  const least = Math.min(...gaps), all = Math.round((t.at(-1) - t[0]) / least), gap = (t.at(-1) - t[0]) / all, back = Math.floor((t[0] - from) / gap + .01);
  return Array.from({ length: back + all + 1 }, (_, i) => t[0] + (i - back) * gap);
}

/**
 * Reads one clip from `from` seconds on. Calls tell(share, canvas, t, last, poses, w, h) as it goes; stop() on the answer ends it.
 * `done` gives what was seen, or fails with the message "stopped", "video", "shape" or anything else.
 */
export function readClip(url, from, tell) {
  let me;
  const done = (async () => {
  const hands = Math.min(phone ? 2 : 4, Math.max(1, (navigator.hardwareConcurrency || 4) - 1));
  const film = Object.assign(document.createElement("video"), { muted: true, playsInline: true, preload: "auto", src: url }), ready = event(film, "loadeddata");
  ready.catch(() => {});                                            // listened for before anything else is awaited; a failure surfaces below
  me = { stopped: false, film, staff: Array.from({ length: hands + 1 }, hire) };
  const alive = () => { if (me.stopped) throw new Error("stopped"); };
  try {
    const [umpire, ...team] = me.staff;
    weights ??= await fetch("./net.bin").then((r) => { if (!r.ok) throw new Error("net"); return r.arrayBuffer(); });
    await Promise.all([ready, umpire.ask("start"), ...team.map((w) => w.ask("start", { weights }))]);
    const small = SIDE / Math.min(film.videoWidth, film.videoHeight), w = Math.round(film.videoWidth * small / 2) * 2, h = Math.round(film.videoHeight * small / 2) * 2;
    if (w * h > 2.2e6) throw new Error("shape");
    const sheet = new OffscreenCanvas(w, h).getContext("2d", { willReadFrequently: true }), to = Math.min(film.duration, from + LIMIT);

    /** Shows the film at time t; answers with the time printed on the frame that really came up. */
    const turnTo = async (t) => {
      const shown = film.requestVideoFrameCallback ? new Promise((r) => film.requestVideoFrameCallback((_, m) => r(m.mediaTime))) : null, there = event(film, "seeked");
      film.currentTime = t; await within(there, 8000); alive();
      return shown ? within(shown, 250, t) : t;
    };
    // how far apart are this film's frames? Then read every one, or every second, third... to get about 30 a second
    const seen = new Set(), base = Math.min(from, Math.max(0, to - .3));
    let echoes = 0;
    for (let i = 0; i < 24; i++) { const ask = base + .002 + i / 100, got = await turnTo(ask); echoes += Math.abs(got - ask) < 1e-4; seen.add(Math.round(got * 1e4) / 1e4); }
    if (echoes > 20) { seen.clear(); for (const t of await gridOf(film, base)) seen.add(t); alive(); }       // Firefox repeats the question instead of the frame's own time
    const times = [...seen].sort((a, b) => a - b), gaps = times.slice(1).map((v, i) => v - times[i]).sort((a, b) => a - b), gap = gaps.length > 3 ? Math.max(1 / 240, gaps[gaps.length >> 1]) : 1 / RATE;
    const step = gap * Math.max(1, Math.round(1 / RATE / gap)), first = times.find((v) => v >= from - 1e-3) ?? from, snap = echoes > 20 ? (t) => first + Math.floor((t - first) / gap + .01) * gap : (t) => t, total = Math.floor((to - first) / step);

    const fresh = newFrames(), found = [], poses = [], size = phone ? 5 : 8, idle = [...team], waiting = []; let colors = null, held = [], done = 0, umpireJobs = 0, lastLook = -1, past = null, lastTime = -1, wake = null, trouble = null;
    const free = () => new Promise((r) => { wake = r; }), poke = () => { wake?.(); wake = null; };
    const jobs = new Set(), launch = (p) => { const q = p.catch((e) => { trouble ??= e; }).finally(() => { jobs.delete(q); poke(); }); jobs.add(q); };
    const send = async (frames) => {
      while (!idle.length) await new Promise((r) => waiting.push(r));
      const mate = idle.pop();
      try {
        const copy = frames.map((f) => ({ t: f.t, pixels: f.pixels.slice().buffer }));
        const out = await mate.ask("ball", { frames: copy, w, h, top: 12 }, copy.map((c) => c.pixels));
        found.push(...out.found); done += out.found.length; tell(done / total, sheet.canvas, frames.at(-2).t, out.found.at(-1), poses, w, h);
      } finally { idle.push(mate); waiting.shift()?.(); }
    };
    for (let i = 0; i < total; i++) {
      while (jobs.size > hands + 2 || umpireJobs > 2) await free();
      alive(); if (trouble) throw trouble;
      const t = snap(await turnTo(first + i * step + gap * .3));
      if (t <= lastTime) continue;
      lastTime = t;
      sheet.drawImage(film, 0, 0, w, h);
      const pixels = sheet.getImageData(0, 0, w, h).data; let change = 0;
      if (past) for (let k = 1; k < pixels.length; k += 388) change += Math.abs(pixels[k] - past[k]);
      if (past && !fresh(change)) continue;                         // a repeated frame
      past = pixels; held.push({ t, pixels });
      if (t - lastLook > .24) {
        lastLook = t; umpireJobs++; const copy = pixels.slice().buffer;
        launch(umpire.ask("court", { t, pixels: copy, w, h }, [copy]).then((o) => { if (o.pose) poses.push(o.pose); colors ??= o.colors; }).finally(() => { umpireJobs--; }));
      }
      if (held.length === size + 2) { launch(send(held)); held = held.slice(-2); }
    }
    if (held.length > 2) launch(send(held));
    while (jobs.size) await free();
    alive(); if (trouble) throw trouble;
    found.sort((a, b) => a.t - b.t); poses.sort((a, b) => a.t - b.t);
    const t = [], uv = [], pick = track(found.map((f) => f.t * 30), found.map((f) => f.list), Math.min(w, h) / 720);
    pick.forEach((k, i) => { if (k >= 0) { t.push(found[i].t); uv.push([found[i].list[k].x, found[i].list[k].y]); } });
    return { w, h, from: first, to, frames: found.length, t, uv, poses: steady(poses, w, h), colors };
  } finally { quit(me); }
  })();
  return { done, stop: () => quit(me) };
}
function quit(me) { if (me.stopped) return; me.stopped = true; me.staff.forEach((w) => w.fire()); me.film.removeAttribute("src"); me.film.load(); }
