"""Search index of the Ortsteile: which municipality a village belongs to.

    python3 werkzeuge/ortsteile.py

Writes daten/ortsteile.json, {RS: [name, ...]}, from two sources:

- the Ortsteile with their own article, as werkzeuge/bekannt.py lists them
  per municipality (daten/bekannt/<Land>.json, "o"),
- villages that German Wikipedia has only as a redirect to their
  municipality or to another Ortsteil ("Höllwangen" -> Überlingen,
  "Reute (Meckenbeuren)" -> Kehlen). Only redirects filed under the
  place categories of a state ("Ort in Baden-Württemberg" and below,
  e.g. "Ort im Bodenseekreis") are taken.

The redirects are kept in ../deutschlandkarte_rohdaten/weiterleitungen.json
(an hour or more to fetch, Wikipedia throttles). Run it after bekannt.py.
"""

import glob
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
API = "https://de.wikipedia.org/w/api.php"
AGENT = "deutschlandkarte-build/1.0 (offline data build; python urllib)"
STATES = {
    "01": "Schleswig-Holstein", "02": "Hamburg", "03": "Niedersachsen", "04": "Bremen",
    "05": "Nordrhein-Westfalen", "06": "Hessen", "07": "Rheinland-Pfalz",
    "08": "Baden-Württemberg", "09": "Bayern", "10": "Saarland", "11": "Berlin",
    "12": "Brandenburg", "13": "Mecklenburg-Vorpommern", "14": "Sachsen",
    "15": "Sachsen-Anhalt", "16": "Thüringen",
}
# Categories below "Ort in …" that hold no living villages.
SKIP = re.compile(r"Wüstung|Alm in|Liste|Weinort|Kurort|Erholungsort|Ausflugsort|Titularstadt|Kreisfreie Stadt")
DEPTH = 3


def api(**params):
    """One request, at most one a second; waits as long as Wikipedia asks."""
    params.update(action="query", format="json", formatversion=2, maxlag=5)
    for attempt in range(1, 9):
        time.sleep(1)
        try:
            request = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": AGENT})
            result = json.load(urllib.request.urlopen(request, timeout=60))
            if result.get("error", {}).get("code") != "maxlag":
                return result
            wait = 10
        except urllib.error.HTTPError as error:
            wait = int(error.headers.get("Retry-After") or 0) or 30 * attempt
        except OSError:
            wait = 10 * attempt
        print(f"    warte {wait} s …", flush=True)
        time.sleep(wait)
    raise RuntimeError("Wikipedia antwortet nicht")


def pages(**params):
    """All result pages of a query, following "continue"."""
    more = {}
    while True:
        result = api(**params, **more)
        yield result.get("query", {})
        if "continue" not in result:
            return
        more = result["continue"]


def redirects_in(state):
    """Redirect -> target for the redirects filed under "Ort in <state>"
    and its subcategories."""
    seen, found = set(), {}
    level = [f"Kategorie:Ort {'im' if state == 'Saarland' else 'in'} {state}"]
    for _ in range(DEPTH):
        below = []
        for category in level:
            if category in seen or SKIP.search(category):
                continue
            seen.add(category)
            for query in pages(generator="categorymembers", gcmtitle=category, gcmlimit="max",
                               gcmnamespace="0|14", redirects=1):
                for r in query.get("redirects", []):
                    found[r["from"]] = r["to"]
                below += [page["title"] for page in query.get("pages", []) if page["ns"] == 14]
        level = below
    return found


def main():
    # The redirects are kept, as fetching them takes long; delete the file
    # to fetch them anew.
    cache = os.path.join(ROOT, "..", "deutschlandkarte_rohdaten", "weiterleitungen.json")
    redirects = json.load(open(cache, encoding="utf-8")) if os.path.exists(cache) else {}
    for code, state in STATES.items():
        if code not in redirects:
            redirects[code] = redirects_in(state)
            print(f"{state}: {len(redirects[code])} Weiterleitungen", flush=True)
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(redirects, f, ensure_ascii=False)

    index, places = {}, {}  # RS -> names; article title -> RS
    for path in sorted(glob.glob(os.path.join(DATA, "gemeinden", "*.json"))):
        for m in json.load(open(path, encoding="utf-8")):
            places.setdefault(m.get("WI") or m["GEN"], m["RS"])
    own = {rs: title for title, rs in places.items()}
    for path in sorted(glob.glob(os.path.join(DATA, "bekannt", "*.json"))):
        for rs, entry in json.load(open(path, encoding="utf-8")).items():
            for name, title in entry.get("o", []):
                index.setdefault(rs, []).append(name)
                places.setdefault(title, rs)
    from_articles = sum(map(len, index.values()))

    added = 0
    for code, state in STATES.items():
        new = 0
        for title, target in redirects[code].items():
            rs = places.get(target)
            if not rs or not rs.startswith(code):
                continue
            name = re.sub(r"\s*\(.*\)$", "", title)
            names = index.setdefault(rs, [])
            if name in names or name == re.sub(r"\s*\(.*\)$", "", own.get(rs, "")):
                continue
            names.append(name)
            new += 1
        added += new
        print(f"{state}: {new} Ortsteile aus Weiterleitungen", flush=True)

    path = os.path.join(DATA, "ortsteile.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{from_articles} Ortsteile mit Artikel, {added} aus Weiterleitungen → daten/ortsteile.json "
          f"({os.path.getsize(path) // 1024} KB)", flush=True)


if __name__ == "__main__":
    main()
