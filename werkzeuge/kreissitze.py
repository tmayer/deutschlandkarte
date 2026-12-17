"""Finds the county seat (Kreisstadt) of every Landkreis.

    python3 werkzeuge/kreissitze.py [antwort.csv]

Asks Wikidata for the seat (P36, without an end date) of every county with
a Kreisschlüssel (P440) and the seat's Gemeindeschlüssel (P439). Writes

- SZ = RS, SN = name and SP = label point of the seat municipality to each
  Landkreis in daten/gebiete.json,
- KS = RS of the county it is the seat of to that municipality in
  daten/gemeinden/NN.json.

About 30 seats are kreisfreie Städte outside their county (Landkreis
Karlsruhe -> Karlsruhe); they get KS as well. The Wikidata answer is kept
in ~/Documents/deutschlandkarte_rohdaten/kreissitze.csv; a CSV given as
argument is used instead of asking again (the query service often throttles
to one request a minute). Counties whose Wikidata
entry lacks a seat or names several are fixed in SEATS below. Run it after
kennzeichen_orte.py (vg25_bauen.mjs writes the files anew).
"""

import csv
import glob
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
RAW = os.path.expanduser("~/Documents/deutschlandkarte_rohdaten/kreissitze.csv")
UA = "deutschlandkarte-bekannt/1.0 (offline data build; python urllib)"

QUERY = """
SELECT ?key ?seatKey WHERE {
  ?c wdt:P440 ?key . FILTER(STRLEN(?key) = 5)
  ?c p:P36 ?st . ?st ps:P36 ?seat .
  FILTER NOT EXISTS { ?st pq:P582 [] }
  ?seat wdt:P439 ?seatKey .
}"""

# County -> Gemeindeschlüssel of its seat, where Wikidata has none or several.
SEATS = {
    "08136": "08136088",  # Ostalbkreis: Aalen
    "08436": "08436064",  # Ravensburg
    "09471": "09461000",  # Bamberg (Landkreis): Bamberg
    "01056": "01056039",  # Pinneberg (the administration sits in Elmshorn)
    "09274": "09261000",  # Landshut (Landkreis): Landshut
    "10043": "10043115",  # Neunkirchen: Ottweiler
}


def ags(rs):
    """12-digit Regionalschlüssel -> 8-digit Gemeindeschlüssel."""
    return rs[:5] + rs[9:]


def ask():
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": QUERY})
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/csv"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                rows = list(csv.DictReader(io.StringIO(response.read().decode())))
            break
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 3:
                raise
            wait = int(error.headers.get("Retry-After") or 65)
            print(f"Wikidata bremst, warte {wait} s", flush=True)
            time.sleep(wait)
    with open(RAW, "w", newline="") as f:
        writer = csv.DictWriter(f, ["key", "seatKey"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as f:
            rows = list(csv.DictReader(f))
    else:
        rows = ask()

    files = {}
    by_ags = {}
    for path in sorted(glob.glob(os.path.join(DATA, "gemeinden", "*.json"))):
        with open(path) as f:
            files[path] = json.load(f)
        for m in files[path]:
            m.pop("KS", None)
            by_ags[ags(m["RS"])] = m

    found = {}
    for row in rows:
        if row["seatKey"] in by_ags:
            found.setdefault(row["key"], set()).add(row["seatKey"])

    with open(os.path.join(DATA, "gebiete.json")) as f:
        areas = json.load(f)
    missing = []
    for county in areas["counties"]:
        for field in ("SZ", "SN", "SP"):
            county.pop(field, None)
        if county["BEZ"] in ("Kreisfreie Stadt", "Stadtkreis"):
            continue
        keys = found.get(county["RS"], set())
        key = SEATS.get(county["RS"]) or (next(iter(keys)) if len(keys) == 1 else None)
        if key not in by_ags:
            missing.append(f'{county["RS"]} {county["GEN"]} {sorted(keys)}')
            continue
        seat = by_ags[key]
        county["SZ"] = seat["RS"]
        county["SN"] = seat["GEN"]
        county["SP"] = seat["LP"]
        seat["KS"] = county["RS"]

    with open(os.path.join(DATA, "gebiete.json"), "w") as f:
        json.dump(areas, f, ensure_ascii=False, separators=(",", ":"))
    for path, municipalities in files.items():
        with open(path, "w") as f:
            json.dump(municipalities, f, ensure_ascii=False, separators=(",", ":"))
    seats = sum(1 for c in areas["counties"] if "SZ" in c)
    print(f"{seats} Kreisstädte")
    for line in missing:
        print("ohne Kreisstadt:", line)


if __name__ == "__main__":
    main()
