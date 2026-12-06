// Builds the map data from the BKG's VG25 (administrative areas 1:25 000,
// © BKG, CC BY 4.0):
//
//   brew install gdal tippecanoe          (once)
//   cd werkzeuge && npm install && node vg25_bauen.mjs [path/to/DE_VG25.gpkg]
//
// Download: https://daten.gdz.bkg.bund.de/produkte/vg/vg25_ebenen/aktuell/vg25.utm32s.gpkg.zip
// Default path of the unpacked GeoPackage: ~/Documents/deutschlandkarte_rohdaten/vg25/vg25_ebenen/DE_VG25.gpkg
//
// Writes
//   ../daten/karte.pmtiles        vector tiles with the shapes of all levels
//                                 (layers laender, bezirke, kreise, gemeinden,
//                                 maske); the map loads only the tiles in view
//   ../daten/gebiete.json         states, districts and counties without
//                                 shapes: name, label point, bounding box, area
//   ../daten/gemeinden/<RS>.json  the same for the municipalities of a state
//   ../daten/suche.json           search index
//
// Licence plates (KFZ) and Wikipedia links come from the older files in
// ../topojson and are joined by the regional key (RS). Colour shades (T) are
// chosen so that neighbours differ, also taken from the older topology where
// the area still exists.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import * as topojsonClient from "topojson-client";
import polylabel from "polylabel";

const here = path.dirname(fileURLToPath(import.meta.url));
const gpkg = process.argv[2] || path.join(os.homedir(), "Documents/deutschlandkarte_rohdaten/vg25/vg25_ebenen/DE_VG25.gpkg");
const work = path.join(path.dirname(gpkg), "..", "bau");
const out = (name) => path.join(here, "..", "daten", name);
fs.mkdirSync(work, { recursive: true });

const LAYERS = {
  laender: { table: "vg25_lan", key: "states" },
  bezirke: { table: "vg25_rbz", key: "districts" },
  kreise: { table: "vg25_krs", key: "counties" },
  gemeinden: { table: "vg25_gem", key: "municipalities" },
};
// Land areas only (GF 9), without the condominiums shared with neighbours.
const WHERE = "GF = 9 AND BEZ <> 'Kondominium' AND ARS GLOB '[0-9]*'";

function run(cmd, args) {
  console.log(`$ ${cmd} ${args.map((a) => (/\s/.test(a) ? JSON.stringify(a) : a)).join(" ")}`);
  execFileSync(cmd, args, { stdio: ["ignore", "inherit", "inherit"] });
}

function exportLayer(table, file, { simplify = 0, fields = "ARS AS RS" } = {}) {
  // GeoJSONSeq appends to an existing file instead of replacing it.
  fs.rmSync(file, { force: true });
  run("ogr2ogr", [
    "-f", "GeoJSONSeq", "-overwrite", "-t_srs", "EPSG:4326",
    "-lco", "COORDINATE_PRECISION=6",
    ...(simplify ? ["-simplify", String(simplify)] : []),
    "-dialect", "SQLite",
    "-sql", `SELECT ${fields}, geom FROM ${table} WHERE ${WHERE}`,
    file, gpkg,
  ]);
}

async function* readSeq(file) {
  const lines = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
  for await (const line of lines) {
    const text = line.replace(/^\x1e/, "").trim();
    if (text) yield JSON.parse(text);
  }
}

// ---------------------------------------------------------------------------
// Geometry helpers (planar, good enough for labels, boxes and rough areas)
// ---------------------------------------------------------------------------
const round = (value, digits = 4) => Math.round(value * 10 ** digits) / 10 ** digits;

function ringArea(ring) {
  let sum = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    sum += (ring[j][0] - ring[i][0]) * (ring[j][1] + ring[i][1]);
  }
  return Math.abs(sum / 2);
}

const polygonsOf = (g) => (g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : []);

function summarize(polygons) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  let best = null, bestArea = -1, area = 0;
  for (const polygon of polygons) {
    for (const [x, y] of polygon[0]) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
    const outer = ringArea(polygon[0]);
    area += outer - polygon.slice(1).reduce((s, r) => s + ringArea(r), 0);
    if (outer > bestArea) {
      bestArea = outer;
      best = polygon;
    }
  }
  // Longitude degrees are shorter than latitude degrees; scale x so that
  // polylabel and the area work in roughly true proportions.
  const k = Math.cos((((minY + maxY) / 2) * Math.PI) / 180);
  const [lx, ly] = polylabel(best.map((ring) => ring.map(([x, y]) => [x * k, y])), 0.0005);
  return {
    LP: [round(lx / k), round(ly)],
    BB: [round(minX), round(minY), round(maxX), round(maxY)],
    KM: Math.round(area * k * 111.32 * 110.57),
  };
}

// ---------------------------------------------------------------------------
// Data from the older files: plates, Wikipedia links, colour shades
// ---------------------------------------------------------------------------
function readTopology(file) {
  const topology = JSON.parse(fs.readFileSync(path.join(here, "..", "topojson", file), "utf8"));
  const object = Object.values(topology.objects)[0];
  return { topology, geometries: object.geometries.filter((g) => g.properties.GF == null || g.properties.GF === 4) };
}

// Greedy colouring with four shades over the topology's neighbour graph.
function oldTones({ geometries }) {
  const neighbors = topojsonClient.neighbors(geometries);
  const tones = [];
  geometries.forEach((g, i) => {
    const used = new Set(neighbors[i].map((j) => tones[j]));
    let tone = 0;
    while (used.has(tone) && tone < 3) tone++;
    tones[i] = tone;
  });
  const byRs = new Map();
  geometries.forEach((g, i) => byRs.set(String(g.properties.RS), tones[i]));
  return byRs;
}

const oldCounties = readTopology("germany_counties_with_kfz_full_v2.json");
const oldMunicipalities = readTopology("germany_municipalities_with_wiki.json");
const plates = new Map(oldCounties.geometries.map((g) => [String(g.properties.RS), g.properties.KFZ ? String(g.properties.KFZ).trim() : ""]));
const wiki = new Map();
for (const g of oldMunicipalities.geometries) {
  if (!g.properties.WI) continue;
  const slug = String(g.properties.WI).trim();
  let title;
  try {
    title = decodeURIComponent(slug);
  } catch {
    title = slug;
  }
  wiki.set(String(g.properties.RS), title.replace(/_/g, " "));
}
const tonesOf = { counties: oldTones(oldCounties), municipalities: oldTones(oldMunicipalities) };

// Areas without an old shade (new mergers, districts) get the lowest shade
// not used by any area whose bounding box overlaps theirs.
function assignTones(items, known = new Map()) {
  const overlaps = (a, b) => a.BB[0] <= b.BB[2] && b.BB[0] <= a.BB[2] && a.BB[1] <= b.BB[3] && b.BB[1] <= a.BB[3];
  for (const item of items) if (known.has(item.RS)) item.T = known.get(item.RS);
  let fresh = 0;
  for (const item of items) {
    if (item.T != null) continue;
    fresh++;
    const used = new Set(items.filter((o) => o !== item && o.T != null && overlaps(o, item)).map((o) => o.T));
    item.T = [0, 1, 2, 3].find((t) => !used.has(t)) ?? 0;
  }
  return fresh;
}

// ---------------------------------------------------------------------------
// 1. Attributes, label points and boxes from a simplified export
// ---------------------------------------------------------------------------
const meta = {};
for (const [layer, { table, key }] of Object.entries(LAYERS)) {
  const file = path.join(work, `${layer}_meta.geojsons`);
  exportLayer(table, file, { simplify: 25, fields: "ARS AS RS, GEN, BEZ" });
  const groups = new Map();
  for await (const f of readSeq(file)) {
    const rs = f.properties.RS;
    if (!groups.has(rs)) groups.set(rs, { RS: rs, GEN: f.properties.GEN, BEZ: f.properties.BEZ, polygons: [] });
    groups.get(rs).polygons.push(...polygonsOf(f.geometry));
  }
  meta[key] = [...groups.values()]
    .filter((g) => g.polygons.length)
    .map(({ polygons, ...props }) => ({ ...props, ...summarize(polygons) }))
    .sort((a, b) => a.RS.localeCompare(b.RS));
  console.log(`${layer}: ${meta[key].length}`);
}

for (const c of meta.counties) c.KFZ = plates.get(c.RS) || "";
for (const m of meta.municipalities) {
  if (wiki.has(m.RS)) m.WI = wiki.get(m.RS);
  delete m.BEZ;
}
for (const s of meta.states) delete s.BEZ;
for (const d of meta.districts) delete d.BEZ;
const missingPlates = meta.counties.filter((c) => !c.KFZ).map((c) => `${c.GEN} (${c.RS})`);
if (missingPlates.length) console.log(`counties without plate: ${missingPlates.join(", ")}`);
console.log(`municipalities without Wikipedia link: ${meta.municipalities.filter((m) => !m.WI).length}`);

console.log(`new shades: districts ${assignTones(meta.districts)}, counties ${assignTones(meta.counties, tonesOf.counties)}, municipalities ${assignTones(meta.municipalities, tonesOf.municipalities)}`);

// ---------------------------------------------------------------------------
// 2. Vector tiles from the full-detail shapes
// ---------------------------------------------------------------------------
// Zoom range per layer: coarse levels from far out, municipalities only
// when one zooms in. Beyond the max zoom the map scales the last tiles up.
// All layers end at the same zoom: tiles beyond it are scaled up from the
// last level, which must therefore hold every layer.
const ZOOMS = { laender: [3, 13], bezirke: [5, 13], kreise: [5, 13], gemeinden: [7, 13] };
const tileFiles = [];
for (const [layer, { table }] of Object.entries(LAYERS)) {
  const file = path.join(work, `${layer}.geojsons`);
  exportLayer(table, file);
  const tiles = path.join(work, `${layer}.mbtiles`);
  run("tippecanoe", [
    "-o", tiles, "--force", "--quiet",
    "-l", layer, "-Z", String(ZOOMS[layer][0]), "-z", String(ZOOMS[layer][1]),
    // Shared borders are simplified once, so neighbours meet without gaps.
    "--detect-shared-borders",
    "--no-tile-size-limit", "--no-feature-limit",
    "--simplification", "4",
    file,
  ]);
  tileFiles.push(tiles);
}

// Light veil over everything outside Germany. The tiles hold only a frame
// around the country (MASK_BOX); the map covers the rest of the world with
// a plain rectangle, so there are no millions of empty tiles.
const MASK_BOX = [2, 44.5, 19.5, 57.5];
const maskFile = path.join(work, "maske.geojsons");
fs.rmSync(maskFile, { force: true });
run("ogr2ogr", [
  "-f", "GeoJSONSeq", "-overwrite", "-t_srs", "EPSG:4326", "-lco", "COORDINATE_PRECISION=6",
  "-dialect", "SQLite", "-sql", "SELECT geom FROM vg25_sta WHERE GF = 9 AND GEN = 'Deutschland'",
  maskFile, gpkg,
]);
const holes = [];
for await (const f of readSeq(maskFile)) for (const polygon of polygonsOf(f.geometry)) holes.push(polygon[0]);
const maskGeo = path.join(work, "maske_welt.geojson");
fs.writeFileSync(maskGeo, JSON.stringify({
  type: "Feature",
  properties: {},
  geometry: {
    type: "Polygon",
    coordinates: [[
      [MASK_BOX[0], MASK_BOX[1]], [MASK_BOX[2], MASK_BOX[1]], [MASK_BOX[2], MASK_BOX[3]],
      [MASK_BOX[0], MASK_BOX[3]], [MASK_BOX[0], MASK_BOX[1]],
    ], ...holes],
  },
}));
const maskTiles = path.join(work, "maske.mbtiles");
run("tippecanoe", ["-o", maskTiles, "--force", "--quiet", "-l", "maske", "-Z", "3", "-z", "13", "--no-tile-size-limit", maskGeo]);
tileFiles.push(maskTiles);

// Colour shades are joined into the tiles by RS.
const csv = path.join(work, "toene.csv");
fs.writeFileSync(csv, ["RS,T", ...["districts", "counties", "municipalities"].flatMap((k) => meta[k].map((i) => `"${i.RS}",${i.T}`))].join("\n"));
run("tile-join", ["-o", out("karte.pmtiles"), "--force", "--no-tile-size-limit", "-c", csv, ...tileFiles]);
console.log(`karte.pmtiles: ${(fs.statSync(out("karte.pmtiles")).size / 1024 / 1024).toFixed(1)} MB`);

// ---------------------------------------------------------------------------
// 3. Attribute files and search index
// ---------------------------------------------------------------------------
const strip = (items) => items.map(({ T, ...rest }) => rest);
fs.writeFileSync(out("gebiete.json"), JSON.stringify({
  states: strip(meta.states), districts: strip(meta.districts), counties: strip(meta.counties),
  municipalityCount: meta.municipalities.length,
}));
fs.rmSync(out("gemeinden"), { recursive: true, force: true });
fs.mkdirSync(out("gemeinden"));
for (const state of meta.states) {
  const own = strip(meta.municipalities.filter((m) => m.RS.startsWith(state.RS)));
  fs.writeFileSync(out(`gemeinden/${state.RS}.json`), JSON.stringify(own));
}
const level = { states: 0, counties: 1, municipalities: 2, districts: 3 };
const index = Object.entries(level).flatMap(([key, l]) => meta[key].map((i) => [i.GEN, i.RS, l, i.BB]));
fs.writeFileSync(out("suche.json"), JSON.stringify(index));
for (const name of ["gebiete.json", "suche.json"]) {
  console.log(`${name}: ${(fs.statSync(out(name)).size / 1024).toFixed(0)} KB`);
}
