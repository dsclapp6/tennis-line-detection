import { makePlayer } from "./player.js";
import { makeScene } from "./scene.js";

const $ = (id) => document.getElementById(id);
const video = $("video"), over = $("over"), ink = over.getContext("2d");
const ACCENT = getComputedStyle(document.documentElement).getPropertyValue("--accent");
const calm = matchMedia("(prefers-reduced-motion: reduce)");

const data = await (await fetch("bounces.json")).json();
const short = { touched: "touched", "probably touched": "probably touched", close: "too close", "probably missed": "probably out", missed: "missed" };
const calls = data.bounces.map(() => []); // what the visitor said: at full speed, then after the 3D view
let i = 0, phase = "watch", world, turn = 0;

try { world = makeScene($("space"), data); } catch { $("nospace").hidden = false; }

const player = makePlayer({ video, controls: $("controls"), fps: 50, draw });
// The clips run in real time, so the speeds worth having here are slower than the usual three.
[[0.1, "0.1×"], [0.25, "0.25×"], [1, "1×"]].forEach(([r, t], n) => { const b = $("controls").querySelectorAll("[data-rate]")[n]; b.dataset.rate = r; b.textContent = t; });
const bar = $("controls").querySelector("input");

function ring(x, y, r, width) {
  ink.lineWidth = width;
  ink.strokeStyle = "#fff";
  ink.beginPath(); ink.arc(x, y, r, 0, 7); ink.stroke();
}

function draw(t) {
  const b = data.bounces[i], wide = over.clientWidth, high = over.clientHeight, dpr = Math.min(devicePixelRatio, 2);
  if (over.width !== Math.round(wide * dpr)) { over.width = Math.round(wide * dpr); over.height = Math.round(high * dpr); }
  ink.setTransform(dpr, 0, 0, dpr, 0, 0);
  ink.clearRect(0, 0, wide, high);
  if ($("mark").hidden) {
    const watch = phase === "watch";
    let [x, y, r] = b.ball[watch ? "wide" : "close"][Math.min(b.frames - 1, Math.floor(t * b.fps + 0.01))];
    if (watch) { x = Math.min(1, Math.max(0, x)); y = Math.min(1, Math.max(0, y)); } // still out of the picture: show where it comes in
    ring(x * wide, y * high, Math.max(r * wide * (watch ? 1.5 : 1.3), 13), watch ? 3 : 1.5);
  } else ring(wide / 2, high / 2, (b.patch_radius_mm / b.view) * (wide / 2), 2);
  if (phase === "watch") return;
  // A film frame shows the middle of its own slice of time; between frames the 3D ball keeps moving.
  world?.draw(t * b.fps - 0.5, calm.matches);
}

const mm = (v) => Math.round(Math.abs(v));
const said = { touched: "it touched", missed: "it missed" };
function answer(b) {
  const g = Math.sign(b.gap_mm) * mm(b.gap_mm), E = data.error_mm, give = `give or take ${E} mm`, side = (x) => `${mm(x)} mm ${x < 0 ? "onto" : "short of"} the line`;
  const range = `The best estimate is ${side(g)}, ${give}. It landed between ${side(g - E)} and ${side(g + E)}.`;
  return {
    touched: ["It touched the line.", `The ball flattened onto the line by ${mm(g)} mm, ${give}.`],
    "probably touched": ["Probably touched.", range],
    close: ["Too close to call.", range],
    "probably missed": ["Probably out.", range],
    missed: ["It missed the line.", `The gap was ${mm(g)} mm, ${give}.`],
  }[b.verdict];
}
function clay(b) {
  if (b.verdict.startsWith("probably")) return "The circle is where the film puts the ball. The mark in the clay is too close to the tape to settle it.";
  const at = `The circle is where the film puts the ball. The mark in the clay is centered ${mm(b.clay_mm)} mm from it, measured across the line`;
  return b.clay_repeat_mm > data.error_mm / 2 ? `${at}, but the mark is faint and moves by ${mm(b.clay_repeat_mm)} mm when it is measured again.` : `${at}.`;
}

function picker() {
  $("clips").innerHTML = data.bounces.map((b, n) => {
    const done = calls[n].length > 1 ? short[b.verdict] : "";
    return `<li><button type="button" data-n="${n}" aria-pressed="${n === i}"><img src="clips/${b.id}.jpg" alt="" width="480" height="360"><span>${done ? `${n + 1}: ${done}` : `Ball ${n + 1}`}</span></button></li>`;
  }).join("");
}
$("clips").onclick = (e) => { const b = e.target.closest("button"); if (b) open(+b.dataset.n); };

function show(p) {
  phase = p;
  const watch = p === "watch", b = data.bounces[i];
  $("demo").dataset.phase = p;
  $("ask").hidden = !watch;
  $("views").hidden = watch;
  $("controls").inert = watch;
  $("lefts").hidden = p !== "answer";
  $("again").hidden = p !== "look";
  $("answer").hidden = p !== "answer";
  world?.limits(p === "answer");
  if (p === "answer") {
    const [title, text] = answer(b), v = b.verdict, [one, two] = calls[i];
    $("verdict").textContent = title;
    $("measured").textContent = text;
    $("yours").textContent = v in said ? `You were ${one === v ? "right" : "wrong"} at full speed and ${two === v ? "right" : "wrong"} after the replay.` : `You said ${said[one]}, then ${said[two]}.`;
    $("clay").textContent = clay(b);
    $("next").textContent = i + 1 < data.bounces.length ? "Next ball" : "Back to ball 1";
  }
  left(p === "answer" ? "mark" : "film");
}

function left(what) {
  $("mark").hidden = what !== "mark";
  video.style.visibility = what === "mark" ? "hidden" : "";
  document.querySelectorAll("[data-left]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.left === what));
}
document.querySelectorAll("[data-left]").forEach((b) => (b.onclick = () => left(b.dataset.left)));

function look(name, now) {
  world?.look(name, now);
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.view === name));
}
document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => look(b.dataset.view)));

const trouble = (e) => { console.error(e); $("wait").textContent = "This clip did not load. Pick it again to retry."; $("wait").hidden = false; };

async function open(n) {
  const mine = ++turn;
  i = n;
  calls[n] = [];
  picker();
  $("wait").textContent = "Loading"; $("wait").hidden = false;
  $("enters").hidden = data.bounces[n].ball.wide[0].slice(0, 2).every((v) => v > 0 && v < 1);
  $("mark").src = `clips/${data.bounces[n].id}-mark.jpg`;
  $("question").hidden = true; $("prompt").hidden = false;
  show("watch");
  try {
    await player.load(`clips/${data.bounces[n].id}-wide.mp4`, { fps: 50, play: false });
    if (mine !== turn) return;
    video.loop = false;
    player.speed(1);
    $("wait").hidden = true;
    world?.load(data.bounces[n]).catch(trouble);
  } catch (e) { if (mine === turn) trouble(e); }
}

const watch = () => { video.currentTime = 0; video.play().catch(trouble); };
$("watch").onclick = $("replay").onclick = watch;
video.onended = () => { if (phase === "watch") { $("prompt").hidden = true; $("question").hidden = false; $("question").querySelector("button").focus({ preventScroll: true }); } };

document.querySelectorAll("[data-call]").forEach((b) => (b.onclick = async () => {
  calls[i].push(b.dataset.call);
  if (phase === "look") { // the answer: same patch of ground, from above, on both sides
    picker();
    look("down");
    show("answer");
    $("verdict").focus({ preventScroll: true });
    return;
  }
  const mine = turn;
  show("look");
  look("behind", true);
  try {
    if (!(await player.load(`clips/${data.bounces[i].id}-close.mp4`, { fps: 50 })) || mine !== turn) return;
    video.loop = true;
    bar.step = 0.002; // ten stops per film frame: the ball is on the ground for less than one frame
    player.speed(0.1);
    player.seek((data.bounces[i].flight[0] - 6) / 50); // start just before the bounce
  } catch (e) { trouble(e); }
}));
$("next").onclick = () => open((i + 1) % data.bounces.length);

let grab;
$("space").onpointerdown = (e) => { grab = [e.clientX, e.clientY]; $("space").setPointerCapture(e.pointerId); };
$("space").onpointermove = (e) => {
  if (!grab) return;
  world?.drag(e.clientX - grab[0], e.clientY - grab[1]);
  grab = [e.clientX, e.clientY];
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", false));
};
$("space").onpointerup = $("space").onpointercancel = () => { grab = null; };

open(0);
