"""Postleitzahlen and Vorwahlen of every municipality.

    python3 werkzeuge/vorwahlen_plz.py [antwort.csv]

Asks Wikidata for the postal codes (P281) and dialing codes (P473) of every
municipality with a Gemeindeschlüssel (P439). Writes

- PZ = its postal codes (single codes and ranges like "10115–14199") and
  VW = its dialing codes, the main one first, to each municipality in
  daten/gemeinden/NN.json,
- daten/codes.json for the map's code modes: "m", one row per
  municipality, [RS, lon, lat, EW, postal label, main dialing code], and
  "g", the regions sharing the first digits of their code for the coarser
  zoom levels, [P or V, level, label like "70…", lon, lat, EW]: postal
  codes by their first 1, 2 and 3 digits, dialing codes by "0" and their
  first 1, 2 and 3 digits after it. The label sits at the centre of its
  municipalities, weighted by the root of their population.

Old four-digit codes (before 1993), "W-"/"O-" codes and blank values are
dropped; dialing codes without their leading 0 get it back. The main
dialing code is the one whose Ortsnetz is named like the municipality
(Düsseldorf: 0211, not 0203 Duisburg), from the Bundesnetzagentur's
Vorwahlverzeichnis (~/Documents/deutschlandkarte_rohdaten/bnetza/
NVONB.INTERNET.*.ONB.csv, from the Vorwahlverzeichnis_ONB.zip on its page
"Ortsnetzbereiche, -kennzahlen und -bereichsgrenzen"). A municipality
Wikidata knows no code for gets the code of the Ortsnetz of its name, if
that name is unique in Germany. The Wikidata
answer is kept in ~/Documents/deutschlandkarte_rohdaten/codes.csv; a CSV
given as argument is used instead of asking again. Run it after
vg25_bauen.mjs, which writes the municipality files anew.
"""

import collections
import csv
import glob
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
RAW = os.path.expanduser("~/Documents/deutschlandkarte_rohdaten/codes.csv")
ONB = os.path.expanduser("~/Documents/deutschlandkarte_rohdaten/bnetza/NVONB.INTERNET.*.ONB.csv")
UA = "deutschlandkarte-bekannt/1.0 (offline data build; python urllib)"

QUERY = """
SELECT ?key ?plz ?vw WHERE {
  ?g wdt:P439 ?key . FILTER(STRLEN(?key) = 8)
  OPTIONAL { ?g wdt:P281 ?plz }
  OPTIONAL { ?g wdt:P473 ?vw }
}"""

POSTAL = re.compile(r"(\d{5})(?:\s*[–-]\s*(\d{5}))?")


def ags(rs):
    """12-digit Regionalschlüssel -> 8-digit Gemeindeschlüssel."""
    return rs[:5] + rs[9:]


def ask():
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": QUERY})
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/csv"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                rows = list(csv.DictReader(io.StringIO(response.read().decode())))
            break
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 3:
                raise
            wait = int(error.headers.get("Retry-After") or 65)
            print(f"Wikidata bremst, warte {wait} s", flush=True)
            time.sleep(wait)
    with open(RAW, "w", newline="") as f:
        writer = csv.DictWriter(f, ["key", "plz", "vw"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def postal(value):
    """"10115–14199" or "88400", or None for anything else."""
    match = POSTAL.fullmatch(value.strip())
    if not match:
        return None
    low, high = match.groups()
    return f"{low}–{high}" if high and high != low else low


def dialing(value):
    """"0711", also from "711" or "07 11"; None for anything else."""
    digits = value.replace(" ", "")
    if not digits.isdigit():
        return None
    if not digits.startswith("0"):
        digits = "0" + digits
    return digits if 3 <= len(digits) <= 6 else None


def simple(name):
    """Lower case letters only: "Biberach a.d. Riß" -> "biberachadriß"."""
    return re.sub(r"[^a-zäöüß]", "", name.lower())


def ortsnetze():
    """Dialing code -> simplified Ortsnetz name, from the newest list."""
    path = sorted(glob.glob(ONB))[-1]
    with open(path, encoding="utf-8") as f:
        return {"0" + row["Ortsnetzkennzahl"]: simple(row["Ortsnetzname"])
                for row in csv.DictReader(f, delimiter=";") if row["KennzeichenAktiv"] == "1"}


def name_match(code, name, nets):
    """0 Ortsnetz named exactly like the municipality, 1 its name followed
    by more ("Duisburg-Rheinhausen"), 2 none."""
    net = nets.get(code, "")
    if net == name:
        return 0
    return 1 if net.startswith(name) or (net and name.startswith(net)) else 2


def postal_label(codes):
    """The map label: lowest to highest code of the municipality's main
    area, the first two digits at most two apart, where most of its codes
    are (a range counts by its width). Hamburg is 20095–22769 without the
    island Neuwerk (27499), Wiesbaden 65183–65207 without 55246."""
    if len(codes) == 1:
        return codes[0]
    entries = []
    for code in codes:
        low, _, high = code.partition("–")
        high = high or low
        entries.append((low, high, max(1, (int(high) - int(low)) // 5)))
    def weight(first):
        return sum(w for low, _, w in entries if 0 <= int(low[:2]) - first <= 2)
    first = max(sorted({int(low[:2]) for low, _, _ in entries}), key=weight)
    main = [e for e in entries if 0 <= int(e[0][:2]) - first <= 2]
    low, high = min(e[0] for e in main), max(e[1] for e in main)
    return low if low == high else f"{low}–{high}"


def regions(rows):
    """[kind, level, label, lon, lat, EW] of the regions whose codes share
    their first digits, most populous first."""
    members = collections.defaultdict(list)
    for _, lon, lat, ew, label, main in rows:
        for kind, code, start in (("P", label[:5], 0), ("V", main, 1)):
            if not code:
                continue
            for level in (1, 2, 3):
                prefix = code[:start + level]
                members[kind, level, prefix].append((lon, lat, ew, code))
    groups = []
    for (kind, level, prefix), items in members.items():
        weights = [max(1, ew) ** 0.5 for _, _, ew, _ in items]
        total = sum(weights)
        lon = sum(w * i[0] for w, i in zip(weights, items)) / total
        lat = sum(w * i[1] for w, i in zip(weights, items)) / total
        whole = all(i[3] == prefix for i in items)
        groups.append([kind, level, prefix if whole else prefix + "…",
                       round(lon, 4), round(lat, 4), sum(i[2] for i in items)])
    groups.sort(key=lambda g: -g[5])
    return groups


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as f:
            rows = list(csv.DictReader(f))
    else:
        rows = ask()

    found = collections.defaultdict(lambda: (set(), set()))
    for row in rows:
        if row.get("plz") and (code := postal(row["plz"])):
            found[row["key"]][0].add(code)
        if row.get("vw") and (code := dialing(row["vw"])):
            found[row["key"]][1].add(code)

    files = {}
    municipalities = []
    for path in sorted(glob.glob(os.path.join(DATA, "gemeinden", "*.json"))):
        with open(path) as f:
            files[path] = json.load(f)
        for m in files[path]:
            m.pop("PZ", None)
            m.pop("VW", None)
            municipalities.append(m)
    municipalities.sort(key=lambda m: -m.get("EW", 0))

    # Main code: the Ortsnetz of the municipality's name, otherwise the
    # shortest code (Jena: 03641, not 036425).
    nets = ortsnetze()
    by_net = collections.defaultdict(list)
    for code, net in nets.items():
        by_net[net].append(code)
    names = collections.Counter(simple(m["GEN"]) for m in municipalities)
    for m in municipalities:
        postal_codes, dialing_codes = found[ags(m["RS"])]
        name = simple(m["GEN"].split(",")[0].split(" (")[0])
        if not dialing_codes and names[simple(m["GEN"])] == 1 and len(by_net[name]) == 1:
            dialing_codes = set(by_net[name])
        if postal_codes:
            m["PZ"] = sorted(postal_codes)
        if dialing_codes:
            m["VW"] = sorted(dialing_codes, key=lambda c: (name_match(c, name, nets), len(c), c))

    rows = []
    for m in municipalities:
        label = postal_label(m["PZ"]) if "PZ" in m else ""
        main = m["VW"][0] if "VW" in m else ""
        rows.append([m["RS"], *m["LP"], m.get("EW", 0), label, main])
    groups = regions(rows)

    for path, items in files.items():
        with open(path, "w") as f:
            json.dump(items, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(DATA, "codes.json"), "w") as f:
        json.dump({"m": rows, "g": groups}, f, ensure_ascii=False, separators=(",", ":"))
    with_postal = sum(1 for m in municipalities if "PZ" in m)
    with_dialing = sum(1 for m in municipalities if "VW" in m)
    for kind in "PV":
        counts = collections.Counter(g[1] for g in groups if g[0] == kind)
        print(f"{kind}-Regionen je Stufe: {dict(sorted(counts.items()))}")
    print(f"{len(municipalities)} Gemeinden: {with_postal} mit PLZ, {with_dialing} mit Vorwahl")


if __name__ == "__main__":
    main()
