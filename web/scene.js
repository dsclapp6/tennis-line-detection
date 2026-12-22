// One court, one line, one ball. Shows a bounce in slow motion and then turns round the mark it left.
import * as THREE from "./vendor/three.module.min.js";
import { GLTFLoader } from "./vendor/GLTFLoader.js";
import { L, LINES, WIDE } from "./court.js";

const BALL = .033, G = 9.81, at = (x, y, z = 0) => new THREE.Vector3(x, z, L / 2 - y);      // court x, y, z to the scene's x, up, towards you
const GROUND = 0x1d1f19, WHITE = 0xf4f5ec, OPTIC = 0xd8f032, INK = { IN: OPTIC, OUT: WHITE, "TOO CLOSE": 0x9da192 };

export function makeScene(canvas, { still }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.shadowMap.enabled = true;
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(34, 1, .05, 200);
  scene.background = new THREE.Color(GROUND); scene.fog = new THREE.Fog(GROUND, 6, 30);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x50544a, 1.5));
  const sun = new THREE.DirectionalLight(0xfffbe8, 2.6); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.radius = 3; scene.add(sun, sun.target);

  // the ground is painted hard court: fine grit, so that speed and scale can be read
  const grit = document.createElement("canvas"); grit.width = grit.height = 512;
  const g = grit.getContext("2d"), px = g.createImageData(512, 512);
  for (let i = 0; i < px.data.length; i += 4) { const v = Math.random() < .04 ? 255 : 150 + Math.random() * 70; px.data.set([v, v, v, 255], i); }
  g.putImageData(px, 0, 0);
  const map = new THREE.CanvasTexture(grit); map.wrapS = map.wrapT = THREE.RepeatWrapping; map.repeat.set(900, 900); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 8;
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(600, 600), new THREE.MeshLambertMaterial({ map, color: 0x4d5146 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  const paint = new THREE.MeshLambertMaterial({ color: WHITE, emissive: 0x50514b }), faint = new THREE.MeshLambertMaterial({ color: 0x8b8f80 }), strip = (w, len, x, y, parent, up = .001) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, len), paint); m.rotation.x = -Math.PI / 2; m.position.copy(at(x, y, up)); m.receiveShadow = true; parent.add(m); return m;
  };
  const court = new THREE.Group(), lone = new THREE.Group(); scene.add(court, lone);
  strip(.05, 120, -WIDE + .025, 8, lone);
  const lines = LINES.map(([x0, y0, x1, y1], i) => {                         // the rules measure to the outside of the lines, so they are drawn inwards
    const wide = i < 2 ? .1 : .05, up = x0 === x1, len = Math.hypot(x1 - x0, y1 - y0);
    const m = strip(up ? wide : len, up ? len : wide, (x0 + x1) / 2 - (up ? Math.sign(x0) * wide / 2 : 0), (y0 + y1) / 2 + (up ? 0 : Math.sign(L / 2 - y0) * wide / 2), court); m.userData = up ? { x: x0 } : { y: y0 }; return m;
  });

  const ball = new THREE.Group(), plain = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), new THREE.MeshLambertMaterial({ color: OPTIC })); plain.castShadow = true; ball.add(plain); ball.visible = false; scene.add(ball);
  const load = new GLTFLoader();
  load.load("ball.glb", (m) => { m.scene.traverse((o) => { o.castShadow = true; }); ball.remove(plain); ball.add(m.scene); dirty = true; }, undefined, () => {});
  let netWanted = false;
  const wantNet = () => { if (!netWanted) { netWanted = true; load.load("net.glb", (m) => { court.add(m.scene); dirty = true; }, undefined, () => {}); } };

  // what a ball leaves behind: felt rubbed off along its way, thin at the edges
  const rub = document.createElement("canvas"); rub.width = 256; rub.height = 128; const k = rub.getContext("2d");
  for (let i = 0; i < 5200; i++) {
    const a = Math.random() * 7, d = Math.random() ** .62, x = 128 + Math.cos(a) * d * 122, y = 64 + Math.sin(a) * d * 60, dark = Math.random() < .3;
    k.fillStyle = dark ? "rgba(96,108,14,.5)" : `rgba(216,240,50,${(.9 - .7 * d ** 3).toFixed(2)})`; k.fillRect(x, y, 3 + Math.random() * 12, 1 + Math.random() * 1.6);
  }
  const smear = new THREE.CanvasTexture(rub); smear.colorSpace = THREE.SRGBColorSpace; smear.anisotropy = 8;

  const signs = new THREE.Group(); scene.add(signs);
  const sign = (shape, color, opacity, x, y, up, turn = 0) => { const m = new THREE.Mesh(shape, new THREE.MeshBasicMaterial({ color, opacity, transparent: true, depthWrite: false })); m.rotation.set(-Math.PI / 2, 0, turn); m.position.copy(at(x, y, up)); signs.add(m); return m; };

  let dirty = true, act = null, view = null, from = null, glide = 0, drag = 0, since = 0, lift = 0, near = 1, held = null, last = null, lastEdge = null;
  const v = new THREE.Vector3(), s = new THREE.Spherical();
  const resize = () => { const w = canvas.clientWidth, h = canvas.clientHeight; if (w && h) { renderer.setSize(w, h, false); camera.aspect = w / h; dirty = true; } };
  new ResizeObserver(resize).observe(canvas);

  /** Where the ball is, t seconds from the bounce. */
  const flight = (b, t) => { const q = t < 0 ? b.before : b.after, z = BALL + Math.abs(q[2]) * Math.abs(t) - G * t * t / 2; return [b.x + q[0] * t, b.y + q[1] * t, Math.max(BALL, z)]; };
  const ease = (f) => f * f * (3 - 2 * f);

  const draw = (now) => {
    requestAnimationFrame(draw);
    if (!view) return;
    if (act) {
      const { b, quick, long, land } = act, w = (now - act.start) / 1000; let t;
      if (w < long) { const f = 1 - w / long; t = quick ? -.5 * f : -(.012 * f + .24 * f ** 3); }
      else if (w < long + (quick ? 0 : .3)) t = 0;
      else { const a = w - long - (quick ? 0 : .3); t = quick ? a : act.rest * (1 - Math.exp(-a * .9)); if (!quick && a > 6) act = null; if (quick && a > .9) act = null; }
      ball.visible = true; ball.position.copy(at(...flight(b, t))); ball.rotation.set(-t * 60, t * 12, .5);
      if (w >= long && land) { if (act) act.land = null; signs.visible = !quick; land(); }
      const squash = !quick && w >= long && w < long + .3 ? Math.sin((w - long) / .3 * Math.PI) * .22 : 0; ball.userData.squash = squash; ball.position.y -= BALL * squash; dirty = true;
    }
    let f = from ? Math.min(1, (now - from.start) / from.long) : 1;
    if (from && f === 1) from = null;
    if (view.turn && now - since < 60000 && !still) dirty = true;
    if (from) dirty = true;
    if (!dirty) return;
    dirty = false; f = ease(f);
    const mix = (k) => (from ? from.view[k] + (view[k] - from.view[k]) * f : view[k]), sway = view.turn ? view.turn * Math.sin(Math.min(60, (now - since) / 1000) * .16) : 0;
    v.copy(view.target); if (from) v.lerpVectors(from.view.target, view.target, f);
    v.z -= glide * 1.6;
    const r = mix("r") * near;
    s.set(r, Math.min(1.5, Math.max(.08, mix("phi") - glide * .5 + lift)), mix("theta") + sway + drag);
    camera.position.setFromSpherical(s).add(v); camera.lookAt(v);
    const w = canvas.clientWidth, h = canvas.clientHeight; camera.setViewOffset(w, h, (.5 - mix("sx")) * w, (.5 - mix("sy")) * h, w, h);
    scene.fog.near = r * 2.5 + 2; scene.fog.far = r * 9 + 16;
    sun.target.position.copy(v); sun.position.copy(v).add(new THREE.Vector3(-3, 4.2, 2.2).multiplyScalar(Math.max(1, r / 2)));
    const c = sun.shadow.camera, half = Math.max(1.6, r * 1.2); if (c.right !== half) { c.left = c.bottom = -half; c.right = c.top = half; c.near = .1; c.far = 12 * half + 8; c.updateProjectionMatrix(); }
    if (held) { ball.visible = true; ball.position.copy(at(...flight(held.b, held.t))); ball.rotation.set(-held.t * 60, held.t * 12, .5); }
    if (ball.visible) { const size = Math.max(BALL, camera.position.distanceTo(ball.position) * (held ? .002 : .0062)), q = ball.userData.squash || 0; ball.scale.setScalar(size); if (size > BALL) ball.position.y = Math.max(ball.position.y, size); ball.scale.y *= 1 - q; if (q) ball.rotation.set(0, 0, 0); }   // never smaller than a few pixels
    renderer.render(scene, camera);
  };
  requestAnimationFrame(draw); resize();

  return {
    /**
     * Plays the bounce b = { x, y, ex, ey, before, after, call } next to the line's edge, an object { x, y, out: [x, y] } with out pointing off the court.
     * Answers at the moment it lands. quick: full speed from farther away, without showing the mark. alone: only the one line.
     */
    bounce(b, edge, { quick = false, alone = false, sx = .5, sy = .66, off = -.35, near = 1.25, phi = 1.12 } = {}) {
      court.visible = !alone; lone.visible = alone; if (!alone) wantNet();
      for (const m of lines) { const on = edge.out[0] ? m.userData.x === edge.x : m.userData.y === edge.y; m.material = on ? paint : faint; m.position.y = on ? .0015 : .001; }      // only the line that decides is bright
      const gap = Math.hypot(edge.x - b.x, edge.y - b.y), narrow = Math.max(1, 1.25 / camera.aspect), r = (quick ? 5.5 : Math.max(near, 1.9 * gap, 3.4 * Math.max(b.ex, b.ey))) * narrow;
      signs.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); signs.clear(); signs.visible = still && !quick;
      const ink = INK[b.call], turn = Math.atan2(b.before[1], b.before[0]);
      if (b.ex) { sign(new THREE.CircleGeometry(1, 96), ink, .22, b.x, b.y, .003).scale.set(b.ex, b.ey, 1); sign(new THREE.RingGeometry(.975, 1, 96), ink, .95, b.x, b.y, .0035).scale.set(b.ex, b.ey, 1); }
      const left = sign(new THREE.PlaneGeometry(2, 2), 0xffffff, 1, b.x, b.y, .004, turn); left.material.map = smear; left.scale.set(.052, .03, 1);
      if (gap > .08) sign(new THREE.PlaneGeometry(1, 1), OPTIC, .9, (b.x + edge.x) / 2, (b.y + edge.y) / 2, .0032, Math.atan2(edge.y - b.y, edge.x - b.x)).scale.set(gap, Math.max(.004, r * .004), 1);
      const next = { target: at((b.x + edge.x) / 2, (b.y + edge.y) / 2), r, phi, theta: Math.atan2(edge.out[0], -edge.out[1]) + off, sx, sy, turn: quick ? 0 : .6 };
      const now = performance.now(), jump = still || !view; held = null; lift = 0; near = 1; last = b; lastEdge = edge;
      if (!jump) from = { start: now, long: quick ? 1 : 1300, view: { ...view, theta: view.theta + drag } };
      view = next; drag = 0; glide = 0; since = now + 3000; dirty = true;
      const rest = Math.min(.12, .24 * r / narrow / Math.hypot(...b.after));
      if (still) { act = null; ball.visible = true; ball.position.copy(at(...flight(b, quick ? 0 : rest))); return Promise.resolve(); }
      act?.land?.();
      return new Promise((land) => { act = { b, quick, long: quick ? .5 : 3, rest, land, start: now }; });
    },
    /** Where the mark is in the window, in CSS pixels. */
    spot() { const p = view.target.clone().project(camera); return [(p.x + 1) / 2 * canvas.clientWidth, (1 - p.y) / 2 * canvas.clientHeight]; },
    /** Holds the ball t seconds from the bounce (negative: before), with the margin drawn, for looking round at leisure. */
    hold(b, edge, t, look = {}) { this.bounce(b, edge, { ...look, quick: false }); act = null; held = { b, t }; signs.visible = true; view.turn = 0; dirty = true; },
    /** Moves the held ball to t; the first call stops the slow motion where it is and holds the last bounce. */
    time(t) { if (!last) return; if (!held) { act?.land?.(); act = null; ball.userData.squash = 0; held = { b: last, t }; signs.visible = true; view.turn = 0; } held.t = t; dirty = true; },
    /** Turns, tilts and comes closer: x and y in fractions of a half turn, k as a factor on the distance. */
    look(x, y = 0, k = 1) { drag += x * Math.PI; lift = Math.min(.9, Math.max(-1, lift + y * Math.PI)); near = Math.min(4, Math.max(.04, near * k)); dirty = true; },
    /** Down to the ball's contact patch and the line beside it. */
    close() { if (!view || !last) return; from = { start: performance.now(), long: still ? 1 : 900, view: { ...view, theta: view.theta + drag, r: view.r * near, phi: view.phi + lift } }; const gap = Math.hypot(lastEdge.x - last.x, lastEdge.y - last.y); view = { ...view, target: at((last.x + lastEdge.x) / 2, (last.y + lastEdge.y) / 2), r: Math.max(.3, 1.7 * gap) * Math.max(1, 1.25 / camera.aspect), phi: .6, sx: .5, sy: .55 }; drag = lift = 0; near = 1; dirty = true; },
    glide(p) { if (p !== glide) { glide = p; dirty = true; } },
    nudge(d) { drag += d; dirty = true; },
  };
}
