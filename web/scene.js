// The bounce in 3D: the real court flattened out, the measured flight, and the patch where the ball met the ground.
// World units are meters: x along the line, y across it, z up. Time is in film frames.
import * as THREE from "./vendor/three.module.min.js";

export const VIEWS = { behind: [180, 9], side: [-90, 9], down: [-90, 89.9] }; // degrees around, degrees up
const NEAR = 0.4, SPAN = 0.6; // camera distance; width of the ground picture

export function makeScene(canvas, { radius, gravity, onGround }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.shadowMap.enabled = true;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#b7c6cf");
  const camera = new THREE.PerspectiveCamera(30, 4 / 3, 0.01, 30);
  scene.add(new THREE.HemisphereLight("#ffffff", "#c98a5c", 1.6));
  const sun = new THREE.DirectionalLight("#fff4e0", 3);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -0.8, right: 0.8, top: 0.8, bottom: -0.8, near: 0.1, far: 4 });
  scene.add(sun, sun.target);

  const court = new THREE.Group();
  scene.add(court);
  const beyond = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshBasicMaterial());
  beyond.position.z = -0.0005;
  // The photograph covers SPAN by SPAN. Along the line it is repeated in mirror image, so that the court goes on when the camera is far back; across the line it fades out.
  const long = new THREE.PlaneGeometry(25 * SPAN, SPAN, 1, 10), fade = [];
  for (let k = 0; k < long.attributes.uv.count; k++) {
    long.attributes.uv.setX(k, (long.attributes.uv.getX(k) - 0.5) * 25 + 0.5);
    fade.push(1, 1, 1, Math.min(1, 5 * (1 - Math.abs(long.attributes.uv.getY(k) * 2 - 1))));
  }
  long.setAttribute("color", new THREE.Float32BufferAttribute(fade, 4));
  const ground = new THREE.Mesh(long, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false }));
  // The photograph already has the sunlight in it, so it is shown as it is, and shadows are laid over it.
  const shade = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), new THREE.ShadowMaterial({ opacity: 0.6 }));
  shade.position.z = 0.0001;
  shade.receiveShadow = true;
  court.add(beyond, ground, shade);

  const ball = new THREE.Group();
  const felt = new THREE.MeshLambertMaterial({ color: "#d3dc3c", transparent: true });
  const seamPaint = new THREE.MeshLambertMaterial({ color: "#f4f4ea", transparent: true });
  const skin = new THREE.Mesh(new THREE.SphereGeometry(radius, 64, 48), felt);
  skin.castShadow = true;
  const seam = Array.from({ length: 200 }, (_, i) => {
    const a = (i / 200) * 2 * Math.PI, p = 0.75;
    return new THREE.Vector3(p * Math.cos(a) + (1 - p) * Math.cos(3 * a), p * Math.sin(a) - (1 - p) * Math.sin(3 * a), 2 * Math.sqrt(p * (1 - p)) * Math.sin(2 * a)).multiplyScalar(radius);
  });
  ball.add(skin, new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(seam, true), 300, 0.0011, 6, true), seamPaint));
  scene.add(ball);

  const patch = new THREE.Mesh(new THREE.CircleGeometry(1, 64), new THREE.MeshBasicMaterial({ color: "#1746a2", transparent: true, opacity: 0.55, depthWrite: false }));
  patch.position.z = 0.0003;
  scene.add(patch);

  const path = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: "#fff", transparent: true, opacity: 0.75 }));   // the measured flight, a few frames each way
  scene.add(path);

  const loader = new THREE.TextureLoader();
  let bounce, aim = [...VIEWS.behind], at = [...aim], measuring = false, turn = 0, back = 1;

  // Where the middle of the ball is at frame f, and how far the ball is pressed in.
  function where(f) {
    const [t0, x, y, ax, ay, az, bx, by, bz] = bounce.flight, a = f - t0, c = a - onGround;
    const slide = Math.min(Math.max(a, 0), onGround) / 2, X = x + (ax + bx) * slide, Y = y + (ay + by) * slide;
    if (a < 0) return [x + ax * a, y + ay * a, radius + az * a - (gravity * a * a) / 2, 0];
    if (c > 0) return [X + bx * c, Y + by * c, radius + bz * c - (gravity * c * c) / 2, 0];
    const most = radius - Math.sqrt(radius ** 2 - (bounce.patch_radius_mm / 1000) ** 2), press = most * Math.sin((Math.PI * a) / onGround);
    return [X, Y, radius - press, press];
  }

  return {
    get back() { return back; },
    async load(b) {
      const mine = ++turn, picture = await loader.loadAsync(`clips/${b.id}-ground.jpg`);
      if (mine !== turn) return picture.dispose();
      picture.colorSpace = THREE.SRGBColorSpace;
      picture.anisotropy = 8;
      picture.wrapS = THREE.MirroredRepeatWrapping;
      ground.material.map?.dispose();
      ground.material.map = picture;
      ground.material.needsUpdate = true;
      bounce = b;
      // Tall enough that seen from above it covers the same ground as the picture of the mark.
      camera.fov = 2 * Math.atan((b.view * 0.75) / 1000 / NEAR) * (180 / Math.PI);
      camera.updateProjectionMatrix();
      beyond.material.color.set(b.ground);
      const [x, y] = b.contact;
      court.position.set(x, y, 0);
      sun.target.position.set(x, y, 0);
      sun.position.set(x - 2 * b.sun[0], y - 2 * b.sun[1], -2 * b.sun[2]);
      patch.position.x = x; patch.position.y = y;
      path.geometry.dispose();
      const first = Math.max(0, b.flight[0] - 6), last = Math.min(b.frames - 1, b.flight[0] + onGround + 6);
      path.geometry = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(Array.from({ length: 121 }, (_, k) => new THREE.Vector3(...where(first + ((last - first) * k) / 120)))), 240, 0.0012, 6);
    },
    look(name, now) { aim = [...VIEWS[name]]; if (now) at = [...aim]; },
    drag(dx, dy) { aim = at = [at[0] - dx * 0.4, Math.min(89.9, Math.max(3, at[1] + dy * 0.4))]; },
    measure(on) { measuring = on; },
    // Where a point on the ground, in meters from the landing spot, is on the canvas.
    spot(dx, dy) {
      const p = new THREE.Vector3(bounce.contact[0] + dx, bounce.contact[1] + dy, 0).project(camera);
      return [((p.x + 1) / 2) * canvas.clientWidth, ((1 - p.y) / 2) * canvas.clientHeight];
    },
    draw(f, still) {
      if (!bounce) return;
      const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio, 2);
      if (!w) return;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        renderer.setPixelRatio(dpr);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      }
      at = at.map((v, i) => (still || Math.abs(aim[i] - v) < 0.05 ? aim[i] : v + (aim[i] - v) * 0.16));
      const [x, y, z, press] = where(f), [cx, cy] = bounce.contact, [az, el] = at.map((d) => (d * Math.PI) / 180);
      ball.position.set(x, y, z);
      const above = Math.min(1, Math.max(0, (at[1] - 45) / 30)); // the ball hides the patch from above, and the measurement from any side, so then it turns to glass
      felt.opacity = seamPaint.opacity = 1 - 0.7 * Math.max(above, measuring ? 0.8 : 0);
      skin.castShadow = true;
      const landed = f >= bounce.flight[0];
      const pressing = Math.sqrt(Math.max(0, 2 * radius * press - press * press));
      patch.visible = landed || measuring;
      patch.scale.setScalar(Math.max(1e-5, measuring || f > bounce.flight[0] + onGround / 2 ? bounce.patch_radius_mm / 1000 : pressing));
      // The camera stands back far enough to keep the ball in the picture, and is close when it lands.
      const half = bounce.view / 1000, need = Math.max((z + radius) / (0.75 * half + 0.024), (Math.hypot(x - cx, y - cy) + radius) / half) * 1.05;
      back = 1 + (Math.min(8, (1 + need ** 6) ** (1 / 6)) - 1) * (1 - above);
      path.visible = above < 0.5;
      const lift = 0.024 * back * (1 - above), FAR = NEAR * back;
      camera.position.set(cx + FAR * Math.cos(el) * Math.cos(az), cy + FAR * Math.cos(el) * Math.sin(az), FAR * Math.sin(el) + lift);
      camera.up.set(-Math.cos(az) * Math.sin(el), -Math.sin(az) * Math.sin(el), Math.cos(el));
      camera.lookAt(cx, cy, lift);
      renderer.render(scene, camera);
    },
  };
}
