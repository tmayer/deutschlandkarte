"""Adds population figures (EW) to the area data.

    python3 werkzeuge/einwohner.py [Pfad/zu/AuszugGV3QAktuell.xlsx]

Source: Destatis, Gemeindeverzeichnis GV-ISys ("Gemeinden in Deutschland
nach Fläche, Bevölkerung und Postleitzahl"), Datenlizenz Deutschland 2.0,
https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/

Reads the municipality rows (Satzart 60), sums them up by the leading digits
of the regional key for states, districts and counties, and writes EW into
daten/gebiete.json and daten/gemeinden/NN.json. Run it again after
vg25_bauen.mjs, which rewrites those files. The xlsx is read with the
standard library only.
"""

import glob
import json
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
DEFAULT = os.path.expanduser("~/Documents/deutschlandkarte_rohdaten/destatis/AuszugGV3QAktuell.xlsx")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def rows(path):
    """Rows of the data sheet as {column letter: text}."""
    book = zipfile.ZipFile(path)
    strings = ["".join(t.text or "" for t in item.iter(NS + "t"))
               for item in ET.fromstring(book.read("xl/sharedStrings.xml"))]
    sheet = ET.fromstring(book.read("xl/worksheets/sheet2.xml"))
    for row in sheet.find(NS + "sheetData"):
        cells = {}
        for cell in row:
            value = cell.find(NS + "v")
            if value is None:
                continue
            column = cell.get("r").rstrip("0123456789")
            cells[column] = strings[int(value.text)] if cell.get("t") == "s" else value.text
        yield cells


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    population, names, as_of = {}, {}, None
    for cells in rows(path):
        if cells.get("J", "").endswith("(Jahr)"):
            as_of = cells["J"].split(" ")[0]
        if cells.get("A") != "60" or not cells.get("J"):
            continue
        rs = cells["C"] + cells["D"] + cells["E"] + cells["F"] + cells["G"]
        population[rs] = int(float(cells["J"]))
        # "Hanau, Brüder-Grimm-Stadt" -> state + "Hanau", for municipalities
        # whose key changed after the VG25 date (new status, mergers).
        names.setdefault((rs[:2], cells["H"].split(",")[0].strip()), []).append(rs)

    def total(prefix):
        return sum(n for rs, n in population.items() if rs.startswith(prefix))

    areas_path = os.path.join(DATA, "gebiete.json")
    areas = json.load(open(areas_path))
    for level in ("states", "districts", "counties"):
        for area in areas[level]:
            area["EW"] = total(area["RS"])
    areas["populationAsOf"] = as_of
    with open(areas_path, "w") as f:
        json.dump(areas, f, ensure_ascii=False, separators=(",", ":"))

    found = missing = 0
    for state_path in glob.glob(os.path.join(DATA, "gemeinden", "*.json")):
        municipalities = json.load(open(state_path))
        for municipality in municipalities:
            same_name = names.get((municipality["RS"][:2], municipality["GEN"].split(",")[0].strip()), [])
            if municipality["RS"] in population:
                municipality["EW"] = population[municipality["RS"]]
                found += 1
            elif len(same_name) == 1:
                municipality["EW"] = population[same_name[0]]
                found += 1
            else:
                municipality.pop("EW", None)
                missing += 1
        with open(state_path, "w") as f:
            json.dump(municipalities, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Stand {as_of}: {sum(population.values()):,} Einwohner in {len(population)} Gemeinden; "
          f"{found} Gemeinden zugeordnet, {missing} ohne Zahl".replace(",", "."))


if __name__ == "__main__":
    main()
