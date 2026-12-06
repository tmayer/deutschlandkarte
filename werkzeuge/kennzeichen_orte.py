"""Places every licence plate code roughly where it applies.

    python3 werkzeuge/kennzeichen_orte.py

Reads daten/gebiete.json and daten/gemeinden/*.json (from vg25_bauen.mjs)
and the German Wikipedia "Liste der Kfz-Kennzeichen in Deutschland", whose
"Herleitung" column links the town a code stands for (HMÜ -> Hann. Münden).
Writes daten/kennzeichen.json, a list of

    [code, lon, lat, stack, county RS]

- the main code of a county sits at the county's label point (stack 0),
- an old code (Altkennzeichen) sits at its town, if that is a municipality
  of the county,
- an old code whose town lies in another county is left out there (it is
  placed in that county),
- any other old code (regions, merged towns) is stacked under the main
  code (stack 1, 2, ...).
"""

import glob
import json
import os
import re
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
WIKI = ("https://de.wikipedia.org/w/api.php?action=parse&format=json&formatversion=2"
        "&prop=wikitext&page=Liste_der_Kfz-Kennzeichen_in_Deutschland")


def origins():
    """Code -> Wikipedia title of the town or region it is derived from."""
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
        if code and link:
            found.setdefault(code.group(1), link.group(1).strip())
    return found


def same_place(municipality, title):
    plain = re.sub(r"\s*\(.*\)$", "", title)
    return municipality.get("WI") == title or municipality["GEN"] in (title, plain)


def main():
    areas = json.load(open(os.path.join(DATA, "gebiete.json")))
    by_county = {}
    for path in glob.glob(os.path.join(DATA, "gemeinden", "*.json")):
        for municipality in json.load(open(path)):
            by_county.setdefault(municipality["RS"][:5], []).append(municipality)
    everywhere = [m for ms in by_county.values() for m in ms]
    towns = origins()

    plates, placed, stacked, skipped = [], 0, 0, 0
    for county in areas["counties"]:
        codes = (county.get("KFZ") or "").split()
        if not codes:
            continue
        lon, lat = county["LP"]
        plates.append([codes[0], lon, lat, 0, county["RS"]])
        stack = 0
        for code in codes[1:]:
            title = towns.get(code)
            here = [m for m in by_county.get(county["RS"], []) if title and same_place(m, title)]
            if here:
                town = max(here, key=lambda m: m.get("KM", 0))
                plates.append([code, *town["LP"], 0, county["RS"]])
                placed += 1
            elif title and any(same_place(m, title) for m in everywhere):
                skipped += 1
            else:
                stack += 1
                plates.append([code, lon, lat, stack, county["RS"]])
                stacked += 1

    with open(os.path.join(DATA, "kennzeichen.json"), "w") as f:
        json.dump(plates, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(plates)} Schilder: {placed} Altkennzeichen am Ort, "
          f"{stacked} unter dem Hauptkennzeichen, {skipped} in anderem Kreis")


if __name__ == "__main__":
    main()
