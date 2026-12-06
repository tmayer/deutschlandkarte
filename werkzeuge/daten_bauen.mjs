// Builds the slim data files for the MapLibre map (index.html).
//
//   cd werkzeuge && npm install && node daten_bauen.mjs
//
// Reads the original TopoJSON files in ../topojson and writes
//   ../daten/laender_kreise.json  (states + Regierungsbezirke + counties, one topology)
//   ../daten/gemeinden/<RS>.json  (municipalities per state, loaded lazily)
//   ../daten/suche.json           (search index of all areas)
//
// What it does:
//   - keeps only land areas (GF = 4); water areas of the North Sea, Baltic Sea
//     and Lake Constance are dropped
//   - merges municipalities that are split into several parts (same RS)
//   - keeps only the properties the map uses
//   - precomputes a label point (pole of inaccessibility of the largest part)
//     and the bounding box of each area

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as topojsonClient from "topojson-client";
import * as topojsonServer from "topojson-server";
import polylabel from "polylabel";

const here = path.dirname(fileURLToPath(import.meta.url));
const src = (name) => path.join(here, "..", "topojson", name);
const out = (name) => path.join(here, "..", "daten", name);

function readTopology(file) {
  const topology = JSON.parse(fs.readFileSync(src(file), "utf8"));
  const [objectName] = Object.keys(topology.objects);
  return { topology, object: topology.objects[objectName] };
}

const round = (value, digits = 4) => Math.round(value * 10 ** digits) / 10 ** digits;

function ringArea(ring) {
  let sum = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    sum += (ring[j][0] - ring[i][0]) * (ring[j][1] + ring[i][1]);
  }
  return Math.abs(sum / 2);
}

function polygonsOf(geometry) {
  if (geometry.type === "Polygon") return [geometry.coordinates];
  if (geometry.type === "MultiPolygon") return geometry.coordinates;
  return [];
}

function labelPointOf(geometry) {
  const polygons = polygonsOf(geometry);
  let best = null;
  let bestArea = -1;
  for (const polygon of polygons) {
    const area = ringArea(polygon[0]);
    if (area > bestArea) {
      bestArea = area;
      best = polygon;
    }
  }
  if (!best) return null;
  // Longitude degrees are shorter than latitude degrees in Germany; scale x so
  // that polylabel measures distances roughly in true proportions.
  const k = Math.cos((51 * Math.PI) / 180);
  const scaled = best.map((ring) => ring.map(([x, y]) => [x * k, y]));
  const [x, y] = polylabel(scaled, 0.0005);
  return [round(x / k), round(y)];
}

function bboxOf(geometry) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const polygon of polygonsOf(geometry)) {
    for (const [x, y] of polygon[0]) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
  }
  return [round(minX), round(minY), round(maxX), round(maxY)];
}

function areaKm2(geometry) {
  // Rough planar area, good enough to rank labels by size.
  const k = Math.cos((51 * Math.PI) / 180) * 111.32;
  let sum = 0;
  for (const polygon of polygonsOf(geometry)) {
    sum += ringArea(polygon[0]) - polygon.slice(1).reduce((s, r) => s + ringArea(r), 0);
  }
  return Math.round(sum * k * 110.57);
}

// Removing the water areas leaves small holes (reservoirs, lakes) inside the
// land. They would show up as stray outline pieces, so holes below a size are
// filled again. Real enclaves, such as cities inside a county or Berlin inside
// Brandenburg, are far larger than the limit.
function fillSmallHoles(geometry, maxKm2) {
  const k = Math.cos((51 * Math.PI) / 180) * 111.32 * 110.57;
  const keep = (polygon) => [polygon[0], ...polygon.slice(1).filter((ring) => ringArea(ring) * k >= maxKm2)];
  if (geometry.type === "Polygon") return { ...geometry, coordinates: keep(geometry.coordinates) };
  if (geometry.type === "MultiPolygon") return { ...geometry, coordinates: geometry.coordinates.map(keep) };
  return geometry;
}
let filledHoles = 0;
function countHoles(geometry) {
  return polygonsOf(geometry).reduce((n, p) => n + p.length - 1, 0);
}

// Merges all geometries that share the same key into one geometry and returns
// GeoJSON features with slim properties.
function landFeatures({ topology, object }, keep, maxHoleKm2 = 0) {
  const groups = new Map();
  for (const geometry of object.geometries) {
    const props = geometry.properties;
    if (props.GF != null && props.GF !== 4) continue;
    const key = String(props.RS);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(geometry);
  }
  const features = [];
  for (const [key, geometries] of groups) {
    let geometry = geometries.length === 1
      ? topojsonClient.feature(topology, geometries[0]).geometry
      : topojsonClient.merge(topology, geometries);
    if (maxHoleKm2) {
      const before = countHoles(geometry);
      geometry = fillSmallHoles(geometry, maxHoleKm2);
      filledHoles += before - countHoles(geometry);
    }
    const properties = keep(geometries[0].properties, key);
    properties.LP = labelPointOf(geometry);
    properties.BB = bboxOf(geometry);
    properties.KM = areaKm2(geometry);
    features.push({ type: "Feature", id: key, properties, geometry });
  }
  return features;
}

function writeTopology(file, collections) {
  const objects = {};
  for (const [name, features] of Object.entries(collections)) {
    objects[name] = { type: "FeatureCollection", features };
  }
  const topology = topojsonServer.topology(objects, 5e4);
  fs.mkdirSync(path.dirname(out(file)), { recursive: true });
  fs.writeFileSync(out(file), JSON.stringify(topology));
  const size = (fs.statSync(out(file)).size / 1024 / 1024).toFixed(2);
  const counts = Object.entries(collections).map(([n, f]) => `${n}: ${f.length}`).join(", ");
  console.log(`${file}: ${size} MB (${counts})`);
}

const stateNames = new Map(
  readTopology("germany_states.json").object.geometries.filter((g) => g.properties.GF === 4).map((g) => [String(g.properties.RS), g.properties.GEN])
);

const counties = landFeatures(readTopology("germany_counties_with_kfz_full_v2.json"), (p) => ({
  RS: p.RS,
  GEN: p.GEN,
  BEZ: p.BEZ,
  KFZ: p.KFZ ? String(p.KFZ).trim() : "",
}), 15);

// States are merged from the counties so that their borders match exactly
// and share arcs in the topology.
const countySource = readTopology("germany_counties_with_kfz_full_v2.json");
const countyLand = countySource.object.geometries.filter((g) => g.properties.GF === 4);
const states = [];
for (const rs of [...new Set(countyLand.map((g) => String(g.properties.RS).slice(0, 2)))].sort()) {
  const merged = topojsonClient.merge(
    countySource.topology,
    countyLand.filter((g) => String(g.properties.RS).startsWith(rs))
  );
  const geometry = fillSmallHoles(merged, 15);
  filledHoles += countHoles(merged) - countHoles(geometry);
  states.push({
    type: "Feature",
    id: rs,
    properties: { RS: rs, GEN: stateNames.get(rs), LP: labelPointOf(geometry), BB: bboxOf(geometry), KM: areaKm2(geometry) },
    geometry,
  });
}

// Regierungsbezirke, the level between state and county. Only four states
// still have them; the third digit of a county's RS names its district.
const DISTRICT_NAMES = {
  "051": "Düsseldorf", "053": "Köln", "055": "Münster", "057": "Detmold", "059": "Arnsberg",
  "064": "Darmstadt", "065": "Gießen", "066": "Kassel",
  "081": "Stuttgart", "082": "Karlsruhe", "083": "Freiburg", "084": "Tübingen",
  "091": "Oberbayern", "092": "Niederbayern", "093": "Oberpfalz", "094": "Oberfranken",
  "095": "Mittelfranken", "096": "Unterfranken", "097": "Schwaben",
};
const districts = [];
for (const [rs, name] of Object.entries(DISTRICT_NAMES)) {
  const own = countyLand.filter((g) => String(g.properties.RS).startsWith(rs));
  if (!own.length) throw new Error(`No counties for district ${rs}`);
  const merged = topojsonClient.merge(countySource.topology, own);
  const geometry = fillSmallHoles(merged, 15);
  filledHoles += countHoles(merged) - countHoles(geometry);
  districts.push({
    type: "Feature",
    id: rs,
    properties: { RS: rs, GEN: name, LP: labelPointOf(geometry), BB: bboxOf(geometry), KM: areaKm2(geometry) },
    geometry,
  });
}

const municipalities = landFeatures(readTopology("germany_municipalities_with_wiki.json"), (p) => {
  const props = { RS: p.RS, GEN: p.GEN };
  if (p.WI) {
    // Some slugs in the source are URL-encoded, others are not.
    const slug = String(p.WI).trim();
    try {
      props.WI = decodeURIComponent(slug).replace(/_/g, " ");
    } catch {
      props.WI = slug.replace(/_/g, " ");
    }
  }
  return props;
});

console.log(`filled ${filledHoles} small holes in states, districts and counties`);
writeTopology("laender_kreise.json", { states, districts, counties });
// One municipality file per state, so the map only loads what is in view.
fs.rmSync(out("gemeinden"), { recursive: true, force: true });
for (const state of states) {
  const own = municipalities.filter((f) => f.properties.RS.startsWith(state.id));
  writeTopology(`gemeinden/${state.id}.json`, { municipalities: own });
}

// Search index: every state, district, county and municipality with its label point
// and bounding box. Loaded the first time the search box is used.
const level = { states: 0, counties: 1, municipalities: 2, districts: 3 };
const index = Object.entries({ states, districts, counties, municipalities }).flatMap(([name, features]) =>
  features.map((f) => [f.properties.GEN, f.properties.RS, level[name], f.properties.BB])
);
fs.writeFileSync(out("suche.json"), JSON.stringify(index));
console.log(`suche.json: ${(fs.statSync(out("suche.json")).size / 1024).toFixed(0)} KB (${index.length} entries)`);
