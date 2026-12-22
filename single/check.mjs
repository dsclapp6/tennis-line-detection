// Quick check of the rules that are easy to break, of a saved rally's calls, and of the close-call rounds. Run: node single/check.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import { possible, readRally, margin } from "../web/rally.js";
import { meet } from "./score.mjs";
import { cutOff } from "../web/whole.js";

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

// a clip that stopped downloading is noticed; a whole one, and one that doesn't give its length, are not
const file = fs.readFileSync(new URL("../web/rounds/a13.mp4", import.meta.url)), cut = (...parts) => cutOff(new Blob(parts));
const box = (type, n, size = n) => { const b = Buffer.alloc(n); b.writeUInt32BE(size, 0); b.write(type, 4); return b; };
const long = Buffer.concat([box("mdat", 40, 1)]); long.writeBigUInt64BE(40n, 8);
const webm = (...size) => [Buffer.from([0x1a, 0x45, 0xdf, 0xa3, 0x84, 1, 2, 3, 4, 0x18, 0x53, 0x80, 0x67, ...size]), Buffer.alloc(100)];
assert.equal(await cut(file), false, "a whole clip");
for (const share of [.01, .5, .93, .999]) assert.equal(await cut(file.subarray(0, file.length * share)), true, `the first ${share} of a clip`);
assert.equal(await cut(box("ftyp", 16), long, box("moov", 20)), false, "a long-form length, contents at the end");
assert.equal(await cut(box("ftyp", 16), box("mdat", 40)), true, "a recording that never finished");
assert.equal(await cut(box("ftyp", 16), box("moov", 20), box("mdat", 40, 0)), false, "'to the end of the file'");
assert.deepEqual([await cut(...webm(0x40, 100)), await cut(...webm(0x40, 101)), await cut(...webm(0x01, 255, 255, 255, 255, 255, 255, 255))], [false, true, false], "WebM");
assert.equal(await cut("hello, this is a text file"), false);

// a saved rally (the old Bella Cup sample's court and ball) still gives the same calls
const seen = JSON.parse(fs.readFileSync(new URL("./sample.json", import.meta.url)));
const calls = readRally(seen.t, seen.uv, seen.poses, seen.w, seen.h).bounces.map((b) => margin(b, true));
assert.deepEqual(calls.map((c) => c.call), ["IN", "OUT"]);
assert.deepEqual([calls[1].gap, calls[1].error].map((m) => Math.round(m * 100)), [-86, 21], "the last ball, in centimeters");

// the rounds: our 3D never contradicts the independent answer; where it can't separate in from out it says so
const rounds = JSON.parse(fs.readFileSync(new URL("../web/rounds.json", import.meta.url)));
for (const r of rounds) {
  assert.ok(r.call === r.truth || r.call === "TOO CLOSE", `${r.key}: our ${r.call} against the known ${r.truth}`);
  assert.equal(r.call, Math.abs(r.gap) <= r.error ? "TOO CLOSE" : r.gap > 0 ? "IN" : "OUT", `${r.key}: the call follows the margin`);
  assert.ok(fs.existsSync(new URL(`../web/rounds/${r.key}.mp4`, import.meta.url)) && fs.existsSync(new URL(`../web/rounds/${r.key}.jpg`, import.meta.url)), `${r.key}: clip and still`);
}
console.log("ok");
