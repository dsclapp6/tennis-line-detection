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

// No stepping through the clip before the first call. This has to be listening before the player is.
addEventListener("keydown", (e) => { if (phase === "watch" && [" ", "ArrowLeft", "ArrowRight"].includes(e.key)) e.stopImmediatePropagation(); });

const player = makePlayer({ video, controls: $("controls"), fps: 50, draw });
// The clips run in real time, so the speeds worth having here are slower than the usual three.
[[0.1, "0.1×"], [0.25, "0.25×"], [1, "1×"]].forEach(([r, t], n) => { const b = $("controls").querySelectorAll("[data-rate]")[n]; b.dataset.rate = r; b.textContent = t; });
// Loop only while playing: Chrome would otherwise jump to the start when stepping past the last frame.
video.addEventListener("play", () => { video.loop = phase !== "watch"; });
video.addEventListener("pause", () => { video.loop = false; });
const bar = $("controls").querySelector("input");
$("controls").querySelector(".play").insertAdjacentHTML("afterend", '<button class="btn" type="button" id="landing">Landing</button>');
// Stop in the middle of the time on the ground. Half a frame is added because a frame shows the middle of its slice of time.
const land = () => { video.pause(); player.seek((data.bounces[i].flight[0] + data.onGround / 2 + 0.5) / 50); };
$("landing").onclick = land;
const phone = matchMedia("(max-width: 40rem)");
const see = (id, block = "nearest") => $(id).scrollIntoView({ block, behavior: "instant" });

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
  if (phase === "watch") return measure(b);
  // A film frame shows the middle of its own slice of time; between frames the 3D ball keeps moving.
  world?.draw(t * b.fps - 0.5, calm.matches);
  measure(b);
}

const mm = (v) => Math.round(Math.abs(v));

// The answer drawn on the court: from the edge of the line to the edge of the contact patch, and the error around it.
function measure(b) {
  const pen = $("size").getContext("2d"), wide = $("size").clientWidth, high = $("size").clientHeight, dpr = Math.min(devicePixelRatio, 2);
  if ($("size").width !== Math.round(wide * dpr) || $("size").height !== Math.round(high * dpr)) { $("size").width = Math.round(wide * dpr); $("size").height = Math.round(high * dpr); }
  pen.setTransform(dpr, 0, 0, dpr, 0, 0);
  pen.clearRect(0, 0, wide, high);
  if (phase !== "answer" || !world || world.back > 1.4) return;
  const y0 = b.contact[1], side = y0 > (b.tape[0] + b.tape[1]) / 2 ? 1 : -1, E = data.error_mm / 1000;
  const from = (side > 0 ? Math.max(...b.tape) : Math.min(...b.tape)) - y0, to = from + (side * b.gap_mm) / 1000, out = (0.42 * b.view) / 1000;
  const path = (points, close) => { pen.beginPath(); points.forEach((p, n) => pen[n ? "lineTo" : "moveTo"](...world.spot(...p))); if (close) pen.closePath(); };
  const line = (points, close) => { path(points, close); for (const [w, c] of [[5, "rgb(255 255 255 / 0.85)"], [2, "#111314"]]) { pen.lineWidth = w; pen.strokeStyle = c; pen.stroke(); } };
  path([[-out, to - E], [out, to - E], [out, to + E], [-out, to + E]], true);
  pen.fillStyle = "rgb(255 255 255 / 0.45)"; pen.fill();
  const r = b.patch_radius_mm / 1000;
  path(Array.from({ length: 60 }, (_, n) => [r * Math.cos(n * Math.PI / 30), r * Math.sin(n * Math.PI / 30)]), true);
  pen.fillStyle = "rgb(23 70 162 / 0.4)"; pen.fill();
  pen.lineWidth = 2; pen.strokeStyle = "#1746a2"; pen.stroke();
  const past = out * 1.06;
  line([[-out, from], [past, from]]);
  line([[0, to], [past, to]]);
  line([[out, from], [out, to]]);
  // A label sits just beyond a point, on the side away from the ball.
  const label = (text, x, y) => {
    const [px, py] = world.spot(x, y), [qx, qy] = world.spot(x * 1.1, y), far = Math.hypot(qx - px, qy - py) || 1, ux = (qx - px) / far, uy = (qy - py) / far;
    pen.font = `700 ${wide < 450 ? 14 : 17}px Mona, sans-serif`;
    const w = pen.measureText(text).width + 12, h = wide < 450 ? 22 : 27, push = Math.min(w / 2 / Math.max(Math.abs(ux), 1e-6), h / 2 / Math.max(Math.abs(uy), 1e-6)) + 6;
    const cx = Math.min(wide - w / 2, Math.max(w / 2, px + ux * push)), cy = Math.min(high - h / 2, Math.max(h / 2, py + uy * push));
    pen.fillStyle = "#fff"; pen.fillRect(cx - w / 2, cy - h / 2, w, h);
    pen.fillStyle = "#111314"; pen.textAlign = "center"; pen.textBaseline = "middle"; pen.fillText(text, cx, cy + 1);
  };
  label(`${mm(b.gap_mm)} mm`, past, (from + to) / 2);
  label(`± ${data.error_mm} mm`, -out, to);
}

const said = { touched: "it touched", missed: "it missed" };
const fooled = { J: "The film is misleading because the ball is in the air each time it passes in front of the line." };
function answer(b) {
  const g = Math.sign(b.gap_mm) * mm(b.gap_mm), E = data.error_mm, side = (x) => `${mm(x)} mm ${x < 0 ? "onto" : "short of"} the line`;
  const range = `The edge of the ball is measured ${side(g)}, give or take ${E} mm.`, where = "That is the distance from the edge of the line to the edge of the blue circle.";
  return {
    touched: ["It touched the line.", `The ball reached ${mm(g)} mm onto the line, give or take ${E} mm. ${where}`],
    "probably touched": ["Probably touched.", `${range} ${where}`],
    close: ["Too close to call.", `${range} The error reaches both sides of the edge, so this film can't settle it.`],
    "probably missed": ["Probably out.", `${range} The error just reaches the line, so it isn't certain.`],
    missed: ["It missed the line.", `The gap was ${mm(g)} mm, give or take ${E} mm. ${where}`],
  }[b.verdict];
}
function clay(b) {
  const at = "On the clay, the circle is where the film puts the ball.";
  if (b.verdict.startsWith("probably")) return `${at} The mark in the clay is too close to the tape to settle it.`;
  return `${at} The mark is centered ${mm(b.clay_mm)} mm from it${b.clay_repeat_mm > data.error_mm / 2 ? `, but it is faint, so that is only a rough check` : ""}.`;
}

// Every ball called so far on one ruler: where it landed, how sure that is, and how the visitor did.
function card() {
  const done = data.bounces.map((b, n) => ({ b, n })).filter(({ n }) => calls[n].length > 1), clear = done.filter(({ b }) => b.verdict in said);
  $("card").hidden = !done.length;
  const right = (k) => clear.filter(({ b, n }) => calls[n][k] === b.verdict).length, E = data.error_mm, at = (mm) => `${((Math.max(-60, Math.min(120, mm)) + 60) / 180) * 100}%`;
  $("score").textContent = clear.length ? `At full speed you got ${right(0)} of ${clear.length} right. After the 3D replay, ${right(1)} of ${clear.length}.` : "No clear call yet. A ball too close to the line can't be scored.";
  $("ruler").innerHTML = done.map(({ b, n }) => `<li><span>Ball ${n + 1}</span><svg aria-hidden="true"><rect class="tape" x="0" y="0" width="${at(0)}" height="100%"/><rect class="doubt" x="${at(b.gap_mm - E)}" y="25%" width="${(2 * E / 180) * 100}%" height="50%"/><circle cx="${at(b.gap_mm)}" cy="50%" r="6"/></svg><b>${mm(b.gap_mm)} mm ${b.gap_mm < 0 ? "onto the line" : "outside"}</b></li>`).join("");
}

function picker() {
  card();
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
  world?.measure(p === "answer");
  if (p === "answer") {
    const [title, text] = answer(b), v = b.verdict, [one, two] = calls[i];
    $("verdict").textContent = title;
    $("measured").textContent = b.id in fooled ? `${text} ${fooled[b.id]}` : text;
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
    player.speed(1);
    $("wait").hidden = true;
    world?.load(data.bounces[n]).catch(trouble);
  } catch (e) { if (mine === turn) trouble(e); }
}

const watch = () => { see("film"); video.currentTime = 0; video.play().catch(trouble); };
$("watch").onclick = $("replay").onclick = watch;
video.onended = () => { if (phase === "watch") { $("prompt").hidden = true; $("question").hidden = false; $("question").querySelector("button").focus({ preventScroll: true }); } };

document.querySelectorAll("[data-call]").forEach((b) => (b.onclick = async () => {
  calls[i].push(b.dataset.call);
  if (phase === "look") { // the answer: same patch of ground, from above, on both sides
    picker();
    look("down");
    show("answer");
    land();
    if (phone.matches) see("right", "start");
    $("verdict").focus({ preventScroll: true });
    return;
  }
  const mine = turn;
  show("look");
  look("behind", true);
  if (phone.matches) see("film", "start");
  try {
    if (!(await player.load(`clips/${data.bounces[i].id}-close.mp4`, { fps: 50 })) || mine !== turn) return;
    bar.step = 0.002; // ten stops per film frame: the ball is on the ground for less than one frame
    player.speed(0.25);
    if (phase === "answer") land(); // called again before the clip was ready
    else player.seek((data.bounces[i].flight[0] - 6) / 50); // start just before the bounce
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
