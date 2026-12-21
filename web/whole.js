// Is a video file all there? A download or copy that stopped early still opens, then runs out of pictures.
// Read from the file's own list of parts, so it takes milliseconds however long the clip is.

/** True when an MP4, MOV or WebM is shorter than it says it is. False when it's whole, or when it doesn't say. */
export async function cutOff(file) {
  const read = async (at, n) => new DataView(await file.slice(at, at + n).arrayBuffer()), size = file.size, head = await read(0, 64);
  if (head.byteLength < 12) return false;
  if (head.getUint32(0) === 0x1a45dfa3) {                            // WebM: a header, then one part that holds everything
    const number = (v, at) => { const n = Math.clz32(v.getUint8(at)) - 23; let x = v.getUint8(at) & (0xff >> n), open = x === (0xff >> n); for (let i = 1; i < n; i++) { const b = v.getUint8(at + i); x = x * 256 + b; open &&= b === 0xff; } return { n, x, open }; };
    try {
      const a = number(head, 4), at = 4 + a.n + a.x, v = await read(at, 12); if (v.getUint32(0) !== 0x18538067) return false;
      const b = number(v, 4); return !b.open && at + 4 + b.n + b.x > size;
    } catch { return false; }
  }
  const name = (v) => String.fromCharCode(...new Uint8Array(v.buffer, 4, 4)); let index = false;
  if (name(head) !== "ftyp") return false;
  for (let at = 0; at + 8 <= size;) {                               // MP4 and MOV: a row of parts, each starting with its length
    const v = await read(at, 16), n = v.getUint32(0), part = name(v), long = n === 1 && v.byteLength === 16 ? Number(v.getBigUint64(8)) : n;
    if (part === "moov") index = true;
    if (!n) break;                                                  // "to the end of the file"
    if (long < 8) return false;
    if (at + long > size && ["mdat", "moov", "moof"].includes(part)) return true;
    at += long;
  }
  return !index;                                                    // no table of contents: the recording never finished
}
