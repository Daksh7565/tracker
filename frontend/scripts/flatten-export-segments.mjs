// Runs after `next build` (see package.json).
//
// A static export holds one small prefetch file per page segment, which the browser fetches by a flat name:
//   out/live/__next.!KGFwcCk.live.__PAGE__.txt
// Next 16.5 on Windows builds that name from a path with backslashes, so it writes nested folders instead:
//   out/live/__next.!KGFwcCk/live/__PAGE__.txt
// The browser then gets a 404 for every page link. This moves each file to its flat name.
// On Linux (Render) the files are already flat and this changes nothing.

import { readdir, rename, rm } from "node:fs/promises";
import path from "node:path";

const OUT = path.resolve(import.meta.dirname, "..", "out");

async function filesUnder(dir, rel = []) {
  const found = [];
  for (const e of await readdir(dir, { withFileTypes: true })) {
    if (e.isDirectory()) found.push(...(await filesUnder(path.join(dir, e.name), [...rel, e.name])));
    else found.push([...rel, e.name]);
  }
  return found;
}

async function walk(dir) {
  let moved = 0;
  for (const e of await readdir(dir, { withFileTypes: true })) {
    if (!e.isDirectory()) continue;
    const full = path.join(dir, e.name);
    if (!e.name.startsWith("__next.")) {
      moved += await walk(full);
      continue;
    }
    for (const parts of await filesUnder(full)) {
      await rename(path.join(full, ...parts), path.join(dir, [e.name, ...parts].join(".")));
      moved++;
    }
    await rm(full, { recursive: true });
  }
  return moved;
}

const moved = await walk(OUT);
if (moved) console.log(`flatten-export-segments: moved ${moved} prefetch file(s) to their flat names`);
