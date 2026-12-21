// Quick check of the two rules that are easy to break. Run: node single/check.mjs
import assert from "node:assert/strict";
import { possible } from "../web/rally.js";
import { meet } from "./score.mjs";

const turn = (t, vy, vz = -7, cost = .2, bounce = true) => ({ t, bounce, b: { cost, q: [0, 0, 0, vy, vz] } });
const kept = (...e) => { possible(e); return e.map((o) => o.bounce); };
assert.deepEqual(kept(turn(0, -20), turn(.5, 19, -14, 1.4), turn(1.3, 21)), [true, false, true], "a near player's hit is not a bounce");
assert.deepEqual(kept(turn(0, -20), turn(.5, 0, 0, 9, false), turn(1.2, 21)), [true, false, true], "bounce, hit, bounce the other way");
assert.deepEqual(kept(turn(0, 20), turn(3, 20)), [true, true], "far apart in time: both stay");
assert.deepEqual(kept(), []);

// marks on two straight lines that meet between frames 4 and 5, at frame 4.5
const rows = Array.from({ length: 10 }, (_, i) => ["", "1", String(100 + 10 * i), String(200 + (i < 4.5 ? 20 : -15) * (i - 4.5)), ""]);
const [u, v] = meet(rows, 4);
assert.ok(Math.abs(u - 145) < 1e-6 && Math.abs(v - 200) < 1e-6);
console.log("ok");
