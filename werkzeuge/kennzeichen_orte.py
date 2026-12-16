"""Places every licence plate code roughly where it applies.

    python3 werkzeuge/kennzeichen_orte.py

Reads daten/gebiete.json and daten/gemeinden/*.json (from vg25_bauen.mjs)
and the German Wikipedia "Liste der Kfz-Kennzeichen in Deutschland", whose
"Herleitung" column links the town a code stands for (HMÜ -> Hann. Münden).
Writes daten/kennzeichen.json, a list of

    [code, lon, lat, stack, county RS]

- the main code of a county sits at its town if that is a municipality of
  the county (GÖ at Göttingen), else at the county's label point (stack 0),
- an old code (Altkennzeichen) sits at its town, if that is a municipality
  of the county,
- an old code whose town lies in another county is left out there (it is
  placed in that county),
- any other old code (regions, merged towns) is stacked under the main
  code (stack 1, 2, ...).

Codes the list has but the older county data lacks (BR, reissued for the
Landkreis Karlsruhe) are added to the county's KFZ in daten/gebiete.json.

It also gives every municipality the code of its area: the nearest of the
county's placed codes (KZ, and ZI = index of that area in the county, left
out for the main code) in daten/gemeinden/NN.json. These areas only
approximate the former districts the old codes stand for. Run it after
einwohner.py.
"""

import glob
import json
import math
import os
import re
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
WIKI = ("https://de.wikipedia.org/w/api.php?action=parse&format=json&formatversion=2"
        "&prop=wikitext&page=Liste_der_Kfz-Kennzeichen_in_Deutschland")


def origins():
    """Code -> (Wikipedia title of the town or region it is derived from,
    the cell naming the county or town that issues it)."""
    request = urllib.request.Request(WIKI, headers={"User-Agent": "deutschlandkarte-build/1.0"})
    text = json.load(urllib.request.urlopen(request))["parse"]["wikitext"]
    found = {}
    for row in text.split("\n|-"):
        cells = [line[1:].strip() for line in row.split("\n")
                 if line.startswith("|") and not line.startswith(("|-", "|}"))]
        if len(cells) < 3:
            continue
        cells = [re.sub(r'rowspan="\d+"\s*\|', "", cell) for cell in cells]
        code = re.search(r"#([A-ZÄÖÜ]{1,3})\|", cells[0]) or re.search(r"'''([A-ZÄÖÜ]{1,3})'''", cells[0])
        link = re.search(r"\[\[([^\]|#]+)", cells[2])
        # Town codes (HU for "Stadt [[Hanau]]") stand for the town they name.
        if not link and re.match(r"\s*(Stadt|Gemeinde)\b", cells[1]):
            link = re.search(r"\[\[([^\]|#]+)", cells[1])
        if code:
            found.setdefault(code.group(1), (link.group(1).strip() if link else None, cells[1]))
    return found


def add_missing(areas, by_county, rows):
    """Codes the list has but the county data lacks (BR, reissued for the
    Landkreis Karlsruhe) are added to the county that issues them: one
    named in the list ("Landkreis Karlsruhe"), or the county of a town
    ("Stadt Hanau")."""
    have = {code for county in areas["counties"] for code in (county.get("KFZ") or "").split()}
    named = {}
    for county in areas["counties"]:
        for name in (f"{county['BEZ']} {county['GEN']}", county["GEN"]):
            named.setdefault(name, []).append(county)
    by_name = {}
    for rs, municipalities in by_county.items():
        for m in municipalities:
            by_name.setdefault(m["GEN"], set()).add(rs)
            if m.get("WI"):
                by_name.setdefault(m["WI"], set()).add(rs)
    counties = {county["RS"]: county for county in areas["counties"]}
    added = []
    for code, (_, cell) in rows.items():
        if code in have:
            continue
        links = re.findall(r"\[\[([^\]|#]+)", cell)
        if not links:
            continue
        first = links[0].strip()
        if re.match(r"\s*(Stadt|Gemeinde)\b", cell):
            homes = [counties[rs] for rs in by_name.get(first, ()) if rs in counties]
        else:
            homes = named.get(first, [])
        if len(homes) != 1:
            continue
        homes[0]["KFZ"] = f"{homes[0].get('KFZ', '')} {code}".strip()
        added.append(f"{code} ({homes[0]['GEN']})")
    return added


def same_place(municipality, title):
    plain = re.sub(r"\s*\(.*\)$", "", title)
    return municipality.get("WI") == title or municipality["GEN"] in (title, plain)


def nearest(point, seeds):
    lon, lat = point
    scale = math.cos(math.radians(lat))
    return min(range(len(seeds)), key=lambda i: ((seeds[i][1][0] - lon) * scale) ** 2 + (seeds[i][1][1] - lat) ** 2)


def main():
    areas = json.load(open(os.path.join(DATA, "gebiete.json")))
    files = {path: json.load(open(path)) for path in glob.glob(os.path.join(DATA, "gemeinden", "*.json"))}
    by_county = {}
    for municipalities in files.values():
        for municipality in municipalities:
            municipality.pop("KZ", None)
            municipality.pop("ZI", None)
            by_county.setdefault(municipality["RS"][:5], []).append(municipality)
    everywhere = [m for ms in by_county.values() for m in ms]
    rows = origins()
    towns = {code: title for code, (title, _) in rows.items()}
    added = add_missing(areas, by_county, rows)
    print(f"{len(added)} Kennzeichen ergänzt: {', '.join(added)}")

    plates, placed, stacked, skipped = [], 0, 0, 0
    for county in areas["counties"]:
        codes = (county.get("KFZ") or "").split()
        if not codes:
            continue
        own = by_county.get(county["RS"], [])

        def town_of(code):
            title = towns.get(code)
            here = [m for m in own if title and same_place(m, title)]
            return max(here, key=lambda m: m.get("KM", 0)) if here else None

        lon, lat = county["LP"]
        # The main code often stands for the county ("Landkreis Göttingen"),
        # then its namesake town is the county seat.
        seat = town_of(codes[0]) or next((m for m in own if m["GEN"] == county["GEN"]), None)
        seeds = [(codes[0], seat["LP"] if seat else [lon, lat])]
        plates.append([codes[0], *seeds[0][1], 0, county["RS"]])
        stack = 0
        for code in codes[1:]:
            title = towns.get(code)
            town = town_of(code)
            if town:
                seeds.append((code, town["LP"]))
                plates.append([code, *town["LP"], 0, county["RS"]])
                placed += 1
            elif title and any(same_place(m, title) for m in everywhere):
                skipped += 1
            else:
                stack += 1
                plates.append([code, *seeds[0][1], stack, county["RS"]])
                stacked += 1
        for municipality in own:
            zone = nearest(municipality["LP"], seeds)
            municipality["KZ"] = seeds[zone][0]
            if zone:
                municipality["ZI"] = zone

    with open(os.path.join(DATA, "gebiete.json"), "w") as f:
        json.dump(areas, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(DATA, "kennzeichen.json"), "w") as f:
        json.dump(plates, f, ensure_ascii=False, separators=(",", ":"))
    for path, municipalities in files.items():
        with open(path, "w") as f:
            json.dump(municipalities, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(plates)} Schilder: {placed} Altkennzeichen am Ort, "
          f"{stacked} unter dem Hauptkennzeichen, {skipped} in anderem Kreis")


if __name__ == "__main__":
    main()
