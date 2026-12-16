// Shapes of the states, districts and counties for the overview zooms.
//
//   cd werkzeuge && node uebersicht.mjs [tolerance in degrees]
//
// Reads the GeoJSON files vg25_bauen.mjs leaves in its work folder
// (../deutschlandkarte_rohdaten/vg25/bau) and writes ../daten/uebersicht.json,
// one TopoJSON with the objects states, districts and counties (RS, and the
// colour shade T from toene.csv) and mask, the veil outside Germany.
//
// The map draws these levels from this file below zoom 10 instead of from
// the vector tiles: it is loaded once and stays in memory, so zooming out
// or flying across the country never waits for tiles. The borders are
// simplified once per shared arc, so neighbours still meet without gaps.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import * as topojsonServer from "topojson-server";
import * as topojsonClient from "topojson-client";

const here = path.dirname(fileURLToPath(import.meta.url));
const work = path.join(os.homedir(), "Documents/deutschlandkarte_rohdaten/vg25/bau");
const out = path.join(here, "..", "daten", "uebersicht.json");
const TOLERANCE = Number(process.argv[2] || 0.0006);
const LEVELS = { states: "laender", districts: "bezirke", counties: "kreise" };

async function readSeq(file) {
  const features = [];
  const lines = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
  for await (const line of lines) if (line.trim()) features.push(JSON.parse(line.replace(/^\x1e/, "")));
  return features;
}

const tones = new Map(fs.readFileSync(path.join(work, "toene.csv"), "utf8").split("\n").slice(1)
  .map((line) => line.split(",")).map(([rs, t]) => [rs.replace(/"/g, ""), Number(t)]));

const objects = {};
for (const [key, layer] of Object.entries(LEVELS)) {
  const features = await readSeq(path.join(work, `${layer}.geojsons`));
  for (const f of features) {
    const rs = String(f.properties.RS);
    f.properties = { RS: rs, ...(tones.has(rs) ? { T: tones.get(rs) } : {}) };
  }
  objects[key] = { type: "FeatureCollection", features };
}

// Douglas-Peucker on every arc; shared arcs are simplified once, so the
// borders of neighbours stay identical. Longitude is scaled to metres-ish.
function simplify(points, tolerance) {
  if (points.length <= 2) return points;
  const keep = new Uint8Array(points.length);
  keep[0] = keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    const [ax, ay] = points[a], [bx, by] = points[b];
    const k = Math.cos((ay * Math.PI) / 180);
    const dx = (bx - ax) * k, dy = by - ay;
    const length = Math.hypot(dx, dy);
    let worst = -1, index = -1;
    for (let i = a + 1; i < b; i++) {
      const px = (points[i][0] - ax) * k, py = points[i][1] - ay;
      const d = length ? Math.abs(dx * py - dy * px) / length : Math.hypot(px, py);
      if (d > worst) { worst = d; index = i; }
    }
    if (worst > tolerance) {
      keep[index] = 1;
      stack.push([a, index], [index, b]);
    }
  }
  const result = points.filter((_, i) => keep[i]);
  // A closed ring needs at least four points.
  if (result.length < 4 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1]) {
    const step = Math.max(1, Math.floor((points.length - 1) / 3));
    return [points[0], points[step], points[Math.min(2 * step, points.length - 2)], points.at(-1)];
  }
  return result;
}

// The veil outside Germany: a frame with the country as its hole.
objects.mask = JSON.parse(fs.readFileSync(path.join(work, "maske_welt.geojson"), "utf8"));

const topology = topojsonServer.topology(objects);
const before = topology.arcs.reduce((n, arc) => n + arc.length, 0);
topology.arcs = topology.arcs.map((arc) => simplify(arc, TOLERANCE));
const after = topology.arcs.reduce((n, arc) => n + arc.length, 0);
const quantized = topojsonClient.quantize(topology, 1e5);
fs.writeFileSync(out, JSON.stringify(quantized));
console.log(`uebersicht.json: ${before} → ${after} Punkte, ${(fs.statSync(out).size / 1024).toFixed(0)} KB`);
