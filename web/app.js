// The page: the opening ball, the real close calls to judge, the rally with its timeline, and the full-screen call.
import { fromCorners, toPicture, LINES, WIDE, SINGLE, SERVE, L } from "./court.js";
import { poseAt, margin, readRally } from "./rally.js";
import { readClip, hire, event, LIMIT } from "./reader.js";
import { cutOff } from "./whole.js";
import { makeScene } from "./scene.js";

const $ = (id) => document.getElementById(id), root = document.documentElement, still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const CORNERS = [[-WIDE, 0], [WIDE, 0], [WIDE, L], [-WIDE, L]], INK = { IN: "#d8f032", OUT: "#f4f5ec", "TOO CLOSE": "#bcc0b0" }, SAY = { IN: "In", OUT: "Out", "TOO CLOSE": "Too close" };
const video = $("video"), over = $("over"), pen = over.getContext("2d"), seek = $("seek"), HINT = "Drag the ball. Tap a call.";
let clip = null, run = null, read = null, scene = null, fixing = null, doubles = true, turn = 0;
// clip: { name, url }   read: { w, h, from, to, t, uv, poses, colors, bounces, path }

/* ---------- small helpers ---------- */
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const say = (text) => { $("status").textContent = text; };
const length = (m) => Math.abs(m) < .995 ? `${Math.round(Math.abs(m) * 100)} cm` : `${Math.abs(m).toFixed(1)} m`;
/** Shows exactly these buttons under the rally. */
const offer = (...ids) => { for (const id of ["go", "stop", "play", "lines", "fix", "fixok", "fixno", "another"]) $(id).hidden = !ids.includes(id); };
const usual = () => offer("play", "lines", "fix", "another");
function oops(title, text, ...ids) { video.pause(); $("oops").hidden = !title; $("oops").children[0].textContent = title; $("oops").children[1].textContent = text; if (title) { seek.value = 0; say(""); offer(...ids); } }

/* ---------- the call ---------- */
/** As large as fits: a word of one or two lines in a box. */
function fit(el, w, h) { el.style.fontSize = "100px"; const r = document.createRange(); r.selectNodeContents(el); const b = r.getBoundingClientRect(); el.style.fontSize = `${Math.min(100 * w / b.width, 100 * h / el.offsetHeight)}px`; }
const stack = (call) => call.replace(" ", "\n");

/** The call fills the screen from the mark outwards, then draws back to it. `under` runs while nothing else can be seen. */
let flooding = 0;                                                    // the newest flood owns the screen
async function flood(call, under) {
  if (still || !scene) { under(); return; }
  const me = turn, mine = ++flooding, f = $("flood"), hide = () => { f.style.display = "none"; f.getAnimations().forEach((a) => a.cancel()); };
  await wait(520); if (me !== turn) { if (mine === flooding) hide(); return; }      // the ball is seen to land first
  const word = f.firstChild, at = scene.spot().map((v) => `${v}px`).join(" "); f.getAnimations().forEach((a) => a.cancel());
  f.dataset.call = call; word.textContent = stack(call); f.style.display = "grid";
  fit(word, innerWidth * .94, innerHeight * .86);
  const circle = (r) => `circle(${r} at ${at})`, all = Math.hypot(innerWidth, innerHeight) + "px";
  await f.animate({ clipPath: [circle("0px"), circle(all)] }, { duration: 420, easing: "cubic-bezier(.3,0,.1,1)", fill: "forwards" }).finished.catch(() => {});
  if (me === turn) { under(); await wait(1050); }
  if (mine !== flooding) return;
  await f.animate({ clipPath: [circle(all), circle("0px")] }, { duration: 560, easing: "cubic-bezier(.7,0,.2,1)", fill: "forwards" }).finished.catch(() => {});
  if (mine === flooding) hide();
}

/** The spot on the nearest line's outer edge, and which way is off the court. */
function edgeOf(b) {
  const half = doubles ? WIDE : SINGLE, sx = Math.sign(b.x) || 1, far = b.y > L / 2;
  return half - Math.abs(b.x) - b.ex < Math.min(b.y, L - b.y) - b.ey ? { x: sx * half, y: b.y, out: [sx, 0] } : { x: b.x, y: far ? L : 0, out: [0, far ? 1 : -1] };
}

/** Without WebGL: the bounce from above, to scale. */
function drawing(b) {
  if (scene) return [];
  const ns = "http://www.w3.org/2000/svg", half = doubles ? WIDE : SINGLE, e = edgeOf(b), r = Math.max(.5, 1.4 * Math.hypot(e.x - b.x, e.y - b.y), 1.3 * Math.max(b.ex, b.ey)), svg = document.createElementNS(ns, "svg");
  const put = (tag, a) => { const n = document.createElementNS(ns, tag); for (const k in a) n.setAttribute(k, a[k]); svg.append(n); };
  svg.setAttribute("viewBox", `${b.x - r} ${-b.y - r} ${2 * r} ${2 * r}`); svg.setAttribute("aria-hidden", "true");
  put("rect", { x: -half, y: -L, width: 2 * half, height: L, fill: "none", stroke: "#f4f5ec", "stroke-width": .05 });
  put("ellipse", { cx: b.x, cy: -b.y, rx: b.ex || .05, ry: b.ey || .05, fill: INK[b.call], "fill-opacity": .4 }); put("circle", { cx: b.x, cy: -b.y, r: .033, fill: INK.IN });
  return [svg];
}

function openCall() { stage("none"); scroll.y = scrollY; $("page").inert = $("foot").inert = true; root.classList.add("calling"); $("call").hidden = false; video.pause(); turn++; }
function closeCall() {
  turn++; stage("none"); $("call").hidden = true; $("page").inert = $("foot").inert = false; root.classList.remove("calling"); scrollTo({ top: scroll.y, behavior: "instant" }); rest(); scroll.back?.focus({ preventScroll: true });
}
const scroll = { y: 0, back: null };
const answers = (...list) => { $("answers").replaceChildren(...list.map(([text, go, main]) => make("button", { type: "button", textContent: text, className: main ? "main" : "", onclick: go }))); };
function big(text, call = "") { const w = $("word"); w.textContent = text; w.dataset.call = call; if (!text) return; const s = getComputedStyle($("call")), wide = innerWidth - 2 * parseFloat(s.paddingLeft); fit(w, Math.min(wide, innerWidth * .8), innerHeight * (innerWidth < innerHeight ? .24 : .3)); }

/** One bounce in slow motion, then its call. `under` fills in the rest of the result. */
async function play3d(b, under, look = {}) {
  const me = turn;
  big("In or out?"); $("by").textContent = ""; $("flat").replaceChildren(); answers();
  await scene?.bounce(b, edgeOf(b), look);
  if (me !== turn) return;
  await flood(b.call, () => { big(stack(b.call), b.call); $("flat").replaceChildren(...drawing(b)); under(); $("answers").firstChild?.focus({ preventScroll: true }); });
}

/** One of the rally's bounces, full screen. */
function showCall(i) {
  if ($("call").hidden) { scroll.back = document.activeElement; openCall(); } else turn++;
  stage("none"); const b = read.bounces[i], v = margin(b, doubles), n = read.bounces.length;
  play3d({ ...b, call: v.call }, () => {
    $("by").textContent = `${length(v.gap)} ${v.gap > 0 ? "inside" : "outside"}, ±\u00a0${length(v.error)}`; stage("own"); when(0);
    answers(...(n > 1 ? [["Next bounce", () => showCall((i + 1) % n), true]] : []), ["Back to the rally", closeCall, n < 2]);
  });
}

/* ---------- the rounds: real close calls ---------- */
let rounds = null; const score = { i: 0, right: 0 }, cv = $("clipv"), photo = $("real");
// rounds.json: [{ key, line, truth, proof, gap, error, call, bounce, still, ring, mark, line: [[u, v], [u, v]] }], made by rounds/fit.mjs
const edgeLine = (r) => ({ x: r.bounce.x, y: r.line === "far baseline" ? L : L - SERVE, out: [0, 1] });
/** Which of the call's parts are showing: clip, look (the held bounce), verdict, own (a bounce of your clip), none. */
function stage(name) {
  $("call").dataset.stage = name; cv.hidden = name !== "clip"; photo.hidden = name !== "verdict"; $("when").hidden = !scene || (name !== "look" && name !== "own");
  if (name !== "clip") { cv.pause(); cv.onended = null; }
}
const ms = (t) => (Math.abs(t) < .001 ? "Contact" : `${Math.round(Math.abs(t) * 1000)} ms ${t < 0 ? "before" : "after"}`);
function when(t) { $("t").value = Math.round(t * 1000); $("ms").textContent = ms(t); }
const fail = (title) => { stage("none"); big(title); $("by").textContent = "Reload the page to try again."; answers(["Close", closeCall, true]); $("answers").firstChild.focus({ preventScroll: true }); };

async function startRounds() {
  if ($("call").hidden) { scroll.back = $("game"); openCall(); } else turn++;
  const me = turn; big(""); $("by").textContent = ""; $("flat").replaceChildren(); answers();
  rounds ??= await fetch("./rounds.json").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (me !== turn) return;
  if (!rounds?.length) { rounds = null; fail("No clips."); return; }
  score.i = score.right = 0; clipRound();
}

/** The clip at full speed. It stops just after the bounce. */
async function clipRound() {
  turn++; const me = turn, r = rounds[score.i];
  stage("clip"); big(""); $("by").textContent = `${score.i + 1} of ${rounds.length}`; $("flat").replaceChildren(); answers(["Stop", closeCall]);
  cv.src = `rounds/${r.key}.mp4`;
  try { await event(cv, "loadeddata"); } catch { if (me === turn) fail("Can’t play it."); return; }
  if (me !== turn) return;
  const ended = new Promise((ok) => { cv.onended = ok; });
  if (await cv.play().then(() => true, () => false)) await ended;   // a browser that won't play it by itself shows the last frame
  else cv.currentTime = cv.duration;
  if (me !== turn) return;
  big("In or out?");
  answers(["In", () => look(r, "IN"), true], ["Out", () => look(r, "OUT"), true], ["Again", clipRound]);
  $("answers").firstChild.focus({ preventScroll: true });
}

/** The same bounce in 3D, held still, before any answer: time, turn and zoom, then keep or change the call. */
function look(r, said) {
  if (!scene) { verdict(r, said); return; }
  turn++; stage("look");
  scene.hold({ ...r.bounce, call: "TOO CLOSE" }, edgeLine(r), -.02); when(-.02);
  big(said === "IN" ? "Still in?" : "Still out?"); $("by").textContent = "Slide, drag, zoom.";
  answers(["In", () => verdict(r, "IN"), said === "IN"], ["Out", () => verdict(r, "OUT"), said === "OUT"], ["Closer", () => scene.close()]);
  $("answers").children[said === "IN" ? 0 : 1].focus({ preventScroll: true });
}

/** Right or wrong, then the bounce again, slowly and close up, beside the real frame. */
async function verdict(r, said) {
  turn++; const me = turn, right = said === r.truth, last = score.i + 1 >= rounds.length; score.right += right;
  stage("none"); big(""); $("by").textContent = ""; answers();
  if (scene) { scene.hold({ ...r.bounce, call: r.call }, edgeLine(r), 0); scene.close(); }
  await flood(r.truth, () => {
    stage("verdict"); big(right ? "Right." : "Wrong.", r.truth);
    const ours = r.call === "TOO CLOSE" ? `Our 3D can’t tell: ${length(r.gap)} ${r.gap > 0 ? "in" : "out"}, ±\u00a0${length(r.error)}.` : `Our 3D: ${length(r.gap)} ${r.gap > 0 ? "in" : "out"}, ±\u00a0${length(r.error)}.`;
    $("by").textContent = `${SAY[r.truth]}. ${r.proof} ${ours}${last ? ` You got ${score.right} of ${rounds.length}.` : ""}`;
    const svg = photo.lastElementChild, ns = "http://www.w3.org/2000/svg", put = (tag, a) => { const n = document.createElementNS(ns, tag); for (const k in a) n.setAttribute(k, a[k]); svg.append(n); };
    photo.firstElementChild.src = `rounds/${r.key}.jpg`; svg.replaceChildren();
    put("polygon", { points: r.ring.join(" "), class: r.call.replace(" ", "-").toLowerCase() });
    answers(last ? ["Play again", startRounds, true] : ["Next clip", () => { score.i++; clipRound(); }, true], ["Stop", closeCall]);
    $("answers").firstChild.focus({ preventScroll: true });
  });
  if (!scene || still) return;
  const start = performance.now(), slow = (now) => {                       // round and round the contact, slowest at the touch
    if (me !== turn) return;
    const x = ((now - start) / 7000) % 1 * 2 - 1; scene.time(.22 * x ** 3); requestAnimationFrame(slow);
  };
  requestAnimationFrame(slow);
}

/** The opening ball: just inside the left sideline. */
function serve(gap) {
  const b = { x: -WIDE + gap - .03, y: 8.5, ex: 0, ey: 0, before: [0, -21, -6.5] };
  b.after = [0, -21 * .68, 6.5 * .74]; b.gap = gap; b.call = gap > 0 ? "IN" : "OUT"; return b;
}

/* ---------- the opening ---------- */
const tall = () => innerWidth < innerHeight, opening = () => ({ alone: true, sx: tall() ? .56 : .7, sy: tall() ? .72 : .6, off: -.95, near: tall() ? .85 : 1.15 }), first = serve(.02);
/** The page's own ball, at rest beside its mark. */
async function rest() { if (scene) { const me = turn; await scene.bounce(first, edgeOf(first), opening()); return me === turn; } }
async function begin() { if (await rest() && scrollY < innerHeight / 2 && $("call").hidden) await flood(first.call, () => {}); }

/* ---------- opening a clip ---------- */
function stop() { run?.stop(); run = null; document.body.classList.remove("busy"); }
async function open(next) {
  stop(); endFix(); oops("");
  if (clip) URL.revokeObjectURL(clip.url);
  clip = next; read = null; show(); say("Opening the clip."); offer();
  video.src = clip.url;
  try { await event(video, "loadeddata"); } catch {
    if (clip === next) oops("Can’t play it.", "Save the clip as an H.264 MP4 and try again.", "another");
    return false;
  }
  $("stage").style.aspectRatio = `${video.videoWidth} / ${video.videoHeight}`; place(); return clip === next;
}

async function take(file) {
  if (!file) return;
  $("rally").scrollIntoView({ behavior: still ? "auto" : "smooth" });
  const refuse = (...why) => { stop(); endFix(); if (clip) URL.revokeObjectURL(clip.url); clip = read = null; video.removeAttribute("src"); show(); oops(...why, "another"); };
  if (!/^video\//.test(file.type) && !/\.(mp4|mov|m4v|webm|mkv)$/i.test(file.name)) { refuse("Not a video.", "Choose an MP4, MOV or WebM clip."); return; }
  if (await cutOff(file).catch(() => false)) { refuse("It’s damaged.", "The end of this file is missing. Copy or download it again."); return; }
  if (!await open({ name: file.name, url: URL.createObjectURL(file) })) return;
  if (video.duration > LIMIT + 1) { say(`Drag the ball to a rally. It reads ${LIMIT} seconds.`); offer("go", "another"); } else analyze(0);
}

async function analyze(from) {
  stop(); endFix(); oops(""); video.pause(); read = null; show(); document.body.classList.add("busy"); offer("stop"); say("Looking for the court and the ball."); seek.value = 0;
  const me = run = readClip(clip.url, from, (share, ...seen) => { if (run === me) { seek.value = 1000 * share; live(...seen); } });
  try {
    const seen = await me.done;
    if (run !== me) return;
    stop(); finish(seen);
  } catch (e) {
    if (run !== me || e.message === "stopped") return;
    stop(); console.error(e);
    e.message === "video" ? oops("It stopped.", "Save the clip as an H.264 MP4 and try again.", "another") : e.message === "shape" ? oops("Too narrow.", "Choose a clip that shows the whole court.", "another") : oops("Lost it.", "Try a shorter clip.", "another");
  }
}

/** Turns what was seen into bounces. Also runs when someone has moved the court. */
function finish(seen) {
  read = { ...seen, ...readRally(seen.t, seen.uv, seen.poses, seen.w, seen.h) }; show(); usual(); video.currentTime = read.from;
  const n = read.bounces.length;
  if (!read.poses.length) { oops("Where’s the court?", "Film from behind the baseline, with the whole court in view.", "fix", "another"); return; }
  if (read.t.length < .15 * read.frames) { oops("Lost the ball.", "Film closer, in 1080p, and hold the camera steady.", "another"); return; }
  if (!n) { oops("No bounce.", "Keep the ball in view before and after it lands.", "fix", "another"); return; }
  say(HINT);
  const gap = (b) => Math.abs(margin(b, doubles).gap); showCall(read.bounces.reduce((a, b, i, all) => (gap(b) < gap(all[a]) ? i : a), 0));   // the closest one first
}

/** The calls, hanging from the timeline. */
function show() {
  const list = $("bounces"); list.replaceChildren(); let last = -1e9;
  read?.bounces.forEach((b, i) => {
    const call = margin(b, doubles).call, f = (b.t - read.from) / (read.to - read.from), li = make("li", {}, make("button", { type: "button", textContent: SAY[call], className: call === "IN" ? "in" : "", onclick: () => showCall(i) }));
    const x = f * list.clientWidth, close = x - last < 22 + 13 * SAY[call].length; if (close) li.className = "low"; else last = x;
    li.style.left = `calc(17px + ${f} * (100% - 34px))`; list.append(li);
  });
  place();
}

/* ---------- the picture and what is drawn on it ---------- */
let frame = { x: 0, y: 0, w: 0, h: 0 };      // where the video's picture sits in its box, in CSS pixels
function place() {
  const box = $("stage").getBoundingClientRect(), vw = video.videoWidth || 16, vh = video.videoHeight || 9, f = Math.min(box.width / vw, box.height / vh) * (fixing ? .62 : 1), dpr = Math.min(2, devicePixelRatio);
  frame = { w: vw * f, h: vh * f, x: (box.width - vw * f) / 2, y: (box.height - vh * f) / 2 };
  Object.assign(video.style, { left: `${frame.x}px`, top: `${frame.y}px`, width: `${frame.w}px`, height: `${frame.h}px` });
  over.width = box.width * dpr; over.height = box.height * dpr; pen.setTransform(dpr, 0, 0, dpr, 0, 0); drawn = null;
  paint();
}

function courtLines(pose, w, h) {
  const f = frame.w / w; pen.strokeStyle = "#f4f5ec"; pen.lineWidth = 2; pen.beginPath();
  for (const [x0, y0, x1, y1] of LINES) for (let i = 0; i <= 12; i++) {
    const [u, v] = toPicture(pose, x0 + (x1 - x0) * i / 12, y0 + (y1 - y0) * i / 12, w, h);
    if (Number.isFinite(u)) pen[i ? "lineTo" : "moveTo"](frame.x + u * f, frame.y + v * f);
  }
  pen.stroke();
}

/** What a run sees while it works. */
function live(canvas, t, last, poses, w, h) {
  const f = frame.w / w; pen.clearRect(0, 0, over.width, over.height); pen.drawImage(canvas, frame.x, frame.y, frame.w, frame.h);
  const pose = poses.at(-1); if (pose && t - pose.t < 1) courtLines(pose, w, h);
  pen.lineWidth = 3; pen.strokeStyle = INK.IN;
  for (const c of last?.list.slice(0, 6) ?? []) if (c.score > 0) { pen.beginPath(); pen.arc(frame.x + c.x * f, frame.y + c.y * f, 10, 0, 7); pen.stroke(); }
}

function paint() {
  if (document.body.classList.contains("busy")) return;
  pen.clearRect(0, 0, over.width, over.height); const t = video.currentTime;
  if (fixing) { courtLines(fromCorners(fixing.spots), fixing.w, fixing.h); return; }
  if (!read) return;
  const pose = poseAt(read.poses, t), f = frame.w / read.w; pen.save(); pen.beginPath(); pen.rect(frame.x, frame.y, frame.w, frame.h); pen.clip();
  if (pose) courtLines(pose, read.w, read.h);
  const trail = read.uv.filter((_, i) => read.t[i] <= t + .01 && read.t[i] > t - .45);
  pen.strokeStyle = INK.IN; pen.lineWidth = 5; pen.lineCap = pen.lineJoin = "round"; pen.beginPath();
  trail.forEach(([x, y], i) => pen[i ? "lineTo" : "moveTo"](frame.x + x * f, frame.y + y * f)); pen.stroke();
  for (const b of read.bounces) if (pose && t >= b.t - .02 && t < b.t + 1.1) {
    const { call } = margin(b, doubles), [u, y] = toPicture(pose, b.x, b.y, read.w, read.h), X = frame.x + u * f, Y = frame.y + y * f, text = SAY[call], size = Math.max(22, frame.w * .045);
    pen.strokeStyle = INK[call]; pen.lineWidth = 4; pen.beginPath(); pen.ellipse(X, Y, 18, 8, 0, 0, 7); pen.stroke();
    pen.font = `800 ${size}px Unbounded, sans-serif`; const wide = pen.measureText(text).width, left = Math.min(frame.x + frame.w - wide - 4, Math.max(frame.x + 4, X - wide / 2)), base = Math.max(frame.y + size, Y - 24);
    pen.lineWidth = size * .2; pen.lineJoin = "miter"; pen.miterLimit = 3; pen.strokeStyle = "#1d1f19"; pen.strokeText(text, left, base); pen.fillStyle = INK[call]; pen.fillText(text, left, base);
  }
  pen.restore();
}

let drawn = null;
function beat() {
  requestAnimationFrame(beat);
  if ($("call").hidden) scene?.glide(Math.min(1, scrollY / innerHeight));
  if (document.body.classList.contains("busy")) return;
  const from = read?.from ?? 0, to = read?.to ?? video.duration, t = video.currentTime;
  if (read && !video.paused && t >= to - .04) { video.currentTime = from; return; }
  if (t === drawn) return;
  drawn = t; paint();
  if (!dragging) seek.value = 1000 * (t - from) / Math.max(.01, to - from);
  seek.setAttribute("aria-valuetext", `${(t - from).toFixed(1)} seconds`);
}
const play = () => { video.playbackRate = .5; video.play().catch(() => {}); };

/* ---------- fixing the court by hand ---------- */
function startFix() {
  oops(""); video.pause(); const { w, h } = read, pose = poseAt(read.poses, video.currentTime, 60);
  fixing = { w, h, spots: pose ? CORNERS.map(([x, y]) => toPicture(pose, x, y, w, h)) : [[w * .08, h * .9], [w * .92, h * .9], [w * .7, h * .35], [w * .3, h * .35]] };
  document.body.classList.add("fixing"); say("Drag the corners onto the outer lines."); offer("fixok", "fixno"); place(); corners(); $("c0").focus({ preventScroll: true });
}
function corners() { const box = $("stage").getBoundingClientRect(), f = frame.w / fixing.w; fixing.spots.forEach(([x, y], i) => { const s = $(`c${i}`).style; s.left = `${Math.min(box.width - 8, Math.max(8, frame.x + x * f))}px`; s.top = `${Math.min(box.height - 8, Math.max(8, frame.y + y * f))}px`; }); paint(); }
function endFix() { if (!fixing) return; fixing = null; document.body.classList.remove("fixing"); place(); }
async function useFix() {
  const { w, h, spots } = fixing, sheet = new OffscreenCanvas(w, h).getContext("2d"), helper = hire(), seen = read; sheet.drawImage(video, 0, 0, w, h);
  say("Lining up the court."); offer();
  try {
    const out = await helper.ask("snap", { pose: fromCorners(spots), pixels: sheet.getImageData(0, 0, w, h).data.buffer, w, h });
    if (read !== seen) return;
    endFix(); finish({ ...seen, poses: Array.from({ length: Math.ceil((seen.to - seen.from) * 2) + 1 }, (_, i) => ({ ...out.pose, t: seen.from + i / 2 })) });
  } catch { if (read === seen) { say("Those corners don’t make a court."); offer("fixok", "fixno"); } } finally { helper.fire(); }
}

/* ---------- wiring ---------- */
for (let i = 0; i < 4; i++) {
  const dot = $(`c${i}`); let grab = null;
  dot.onpointerdown = (e) => { dot.setPointerCapture(e.pointerId); grab = [e.clientX, e.clientY, ...fixing.spots[i]]; e.preventDefault(); dot.focus(); };
  dot.onpointermove = (e) => { if (!grab || !fixing) return; const f = frame.w / fixing.w; fixing.spots[i] = [grab[2] + (e.clientX - grab[0]) / f, grab[3] + (e.clientY - grab[1]) / f]; corners(); };
  dot.onpointerup = dot.onpointercancel = () => { grab = null; };
  dot.onkeydown = (e) => { const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return; e.preventDefault(); const k = e.shiftKey ? 12 : 2; fixing.spots[i] = [fixing.spots[i][0] + d[0] * k, fixing.spots[i][1] + d[1] * k]; corners(); };
}
$("pick").onchange = (e) => { take(e.target.files[0]); e.target.value = ""; };
$("another").onclick = () => $("pick").click();
$("go").onclick = () => analyze(Math.min(video.currentTime, Math.max(0, video.duration - 2)));
$("stop").onclick = () => { stop(); say("Drag the ball to a rally."); offer("go", "another"); place(); };
$("play").onclick = () => (video.paused ? play() : video.pause());
video.onplay = video.onpause = () => { $("play").textContent = video.paused ? "Play" : "Pause"; };
video.onseeked = () => { drawn = null; };
let dragging = false;
seek.oninput = () => { const from = read?.from ?? 0, to = read?.to ?? video.duration; if (Number.isFinite(to) && !run) { dragging = true; video.pause(); video.currentTime = from + seek.value / 1000 * (to - from); } };
seek.onchange = () => { dragging = false; };
$("singles").onchange = (e) => { doubles = !e.target.checked; show(); };
$("fix").onclick = startFix; $("fixok").onclick = useFix; $("fixno").onclick = () => { endFix(); usual(); say(read?.bounces.length ? HINT : ""); };
$("game").onclick = startRounds;
// drag turns and tilts the 3D, two fingers or the wheel zoom
const touch = new Map(), apart = () => { const [a, b] = [...touch.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };
$("call").onpointerdown = (e) => { if (!e.target.closest("button, input, video")) { touch.set(e.pointerId, [e.clientX, e.clientY]); $("call").setPointerCapture(e.pointerId); } };
$("call").onpointermove = (e) => {
  const p = touch.get(e.pointerId); if (!p || !scene) return;
  if (touch.size > 1) { const d0 = apart(); p[0] = e.clientX; p[1] = e.clientY; scene.look(0, 0, d0 / Math.max(1, apart())); return; }
  scene.look((p[0] - e.clientX) * .002, (p[1] - e.clientY) * .002); p[0] = e.clientX; p[1] = e.clientY;
};
$("call").onpointerup = $("call").onpointercancel = (e) => { touch.delete(e.pointerId); };
$("call").addEventListener("wheel", (e) => { if (!scene || e.target.closest("input")) return; e.preventDefault(); scene.look(0, 0, Math.exp(Math.max(-1, Math.min(1, e.deltaY * .002)))); }, { passive: false });
$("t").oninput = () => { const t = $("t").value / 1000; scene?.time(t); $("ms").textContent = ms(t); };
addEventListener("keydown", (e) => {
  if ($("call").hidden || e.target === $("t")) return; if (e.key === "Escape") closeCall();
  const d = { ArrowLeft: [-.03, 0, 1], ArrowRight: [.03, 0, 1], ArrowUp: [0, 0, .85], ArrowDown: [0, 0, 1 / .85] }[e.key]; if (d && scene) { e.preventDefault(); scene.look(...d); }
});
let inside = 0; const files = (e) => [...(e.dataTransfer?.types ?? [])].includes("Files"), off = () => { inside = 0; document.body.classList.remove("drop"); };
addEventListener("dragenter", (e) => { if (files(e)) { e.preventDefault(); inside++; document.body.classList.add("drop"); } });
addEventListener("dragover", (e) => { if (files(e)) e.preventDefault(); });
addEventListener("dragleave", (e) => { if (files(e) && --inside <= 0) off(); });
addEventListener("drop", (e) => { if (!files(e)) return; e.preventDefault(); off(); if (!$("call").hidden) closeCall(); take(e.dataTransfer.files[0]); });
new ResizeObserver(() => { place(); if (fixing) corners(); }).observe($("stage"));

/** What single/sample.json holds: read a clip, then save this. */
export const seen = () => { const { w, h, from, to, frames, t, uv, poses, colors } = read, r = (v, n = 1) => Math.round(v * 10 ** n) / 10 ** n; return JSON.stringify({ w, h, from: r(from, 3), to: r(to, 3), frames, t: t.map((v) => r(v, 4)), uv: uv.map((p) => p.map((v) => r(v, 2))), poses: poses.map((p) => ({ t: r(p.t, 3), H: [...p.H], k: p.k, score: r(p.score, 3) })), colors }); };

try { scene = makeScene($("court"), { still }); } catch (e) { console.warn(e); root.classList.add("plain"); }
requestAnimationFrame(beat); begin();
