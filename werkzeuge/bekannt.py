"""Collects what each municipality is known for: people, companies, sights.

    python3 werkzeuge/bekannt.py           # all states
    python3 werkzeuge/bekannt.py 03 09     # only these states

Source: Wikidata (CC0), queried at https://query.wikidata.org/. No key and no
AI involved; the script only needs the standard library and network access.

For every municipality (matched by its official key, Wikidata P439):
  p  people born there (P19, also in one of its parts)
  f  companies and brands with their seat there or founded there (P159, P740)
  s  sights located there (P131, also in one of its parts)

Items are ranked by the number of Wikipedia language versions (sitelinks), a
rough but robust measure of how well known something is. The top entries per
municipality go to daten/bekannt/NN.json as

    {"<RS>": {"p": [[name, link, description, sitelinks], ...], "f": ..., "s": ...}}

where link is the title of the German Wikipedia article or "wd:Q…" when there
is none. The map adds them up for counties and states. Run it again after
vg25_bauen.mjs when municipalities change.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "daten")
OUT = os.path.join(DATA, "bekannt")
ENDPOINT = "https://query.wikidata.org/sparql"
AGENT = "deutschlandkarte-bekannt/1.0 (offline data build; python urllib)"
KEEP = 5  # per municipality and category; counties and states use the best of these

# Minimum sitelinks for a candidate; keeps the result sets small.
MIN_LINKS = {"p": 3, "f": 2, "s": 2}

# Classes (with all their subclasses) that make an item count as company or
# sight, and classes that rule it out even if it matches.
COMPANY = ["Q4830453", "Q431289"]  # business, brand
NOT_COMPANY = [
    "Q476028", "Q847017",  # football club, sports club
    "Q3918", "Q38723", "Q31855",  # university, higher education, research institute
    "Q327333", "Q7278", "Q1126006",  # government agency, political party, public broadcaster
    "Q79913", "Q163740",  # non-governmental organisation, nonprofit
]
SIGHT = [
    "Q570116",  # tourist attraction
    "Q811979",  # architectural structure
    "Q33506",  # museum
    "Q4989906",  # monument
    "Q839954",  # archaeological site
    "Q22698",  # park
    "Q271669",  # landform (mountains, lakes, …)
    "Q23397",  # lake
    "Q2065736",  # cultural property
]
NOT_SIGHT = [
    "Q1248784", "Q40357", "Q55488", "Q34442",  # airport, prison, railway station, road
    "Q3918", "Q9842", "Q16917",  # university, primary school, hospital
    "Q15284", "Q253019", "Q486972",  # municipality, part of a municipality, settlement
    "Q46831",  # mountain range: spans many places
]
# A sight listed in more places than this is a region, not a sight of the place.
MAX_PLACES = 2


def sparql(query, tries=6):
    data = urllib.parse.urlencode({"query": query}).encode()
    for attempt in range(tries):
        request = urllib.request.Request(ENDPOINT, data=data, headers={
            "User-Agent": AGENT, "Accept": "application/sparql-results+json"})
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.load(response)["results"]["bindings"]
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise
            wait = int(error.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
        except (OSError, json.JSONDecodeError):  # URLError, socket timeouts
            # A timed-out query arrives as cut-off JSON.
            wait = 10 * (attempt + 1)
        if attempt == tries - 1:
            break
        print(f"    warte {wait} s …", flush=True)
        time.sleep(wait)
    raise TimeoutError("Wikidata antwortet nicht")


def qid(binding, key):
    return binding[key]["value"].rsplit("/", 1)[1]


def subclasses(roots):
    found = set()
    for root in roots:
        print(f"  {root}", end="", flush=True)
        found |= {qid(b, "t") for b in sparql(f"SELECT ?t WHERE {{ ?t wdt:P279* wd:{root} }}")}
    print(flush=True)
    return found


CANDIDATES = {
    "p": """SELECT ?ags ?x ?n WHERE {{
      ?m wdt:P439 ?ags . FILTER(STRSTARTS(?ags, "{prefix}"))
      ?x wdt:P19/wdt:P131? ?m ; wdt:P31 wd:Q5 ; wikibase:sitelinks ?n .
      FILTER(?n >= {min})
    }}""",
    "f": """SELECT ?ags ?x ?n (GROUP_CONCAT(DISTINCT ?type) AS ?types) WHERE {{
      ?m wdt:P439 ?ags . FILTER(STRSTARTS(?ags, "{prefix}"))
      ?x wdt:P159|wdt:P740 ?m ; wikibase:sitelinks ?n .
      FILTER(?n >= {min})
      ?x wdt:P31 ?type .
    }} GROUP BY ?ags ?x ?n""",
    "s": """SELECT ?ags ?x ?n (GROUP_CONCAT(DISTINCT ?type) AS ?types) WHERE {{
      ?m wdt:P439 ?ags . FILTER(STRSTARTS(?ags, "{prefix}"))
      ?x wdt:P131/wdt:P131? ?m ; wikibase:sitelinks ?n .
      FILTER(?n >= {min})
      ?x wdt:P31 ?type .
    }} GROUP BY ?ags ?x ?n""",
}


def candidates(kind, prefix, counties):
    """Rows for one state; split into counties if the state is too big."""
    try:
        return sparql(CANDIDATES[kind].format(prefix=prefix, min=MIN_LINKS[kind]), tries=2)
    except TimeoutError:
        if len(prefix) >= 5:
            raise
        print(f"    {kind}: zu groß, frage kreisweise ab", flush=True)
        rows = []
        for county in counties:
            rows += sparql(CANDIDATES[kind].format(prefix=county, min=MIN_LINKS[kind]))
        return rows


def details(ids):
    """Label, description and German Wikipedia title for each item."""
    found = {}
    ids = sorted(ids)
    for start in range(0, len(ids), 150):
        values = " ".join(f"wd:{i}" for i in ids[start:start + 150])
        for b in sparql(f"""SELECT ?x ?l ?d ?t WHERE {{
          VALUES ?x {{ {values} }}
          ?x rdfs:label ?l . FILTER(LANG(?l) = "de")
          OPTIONAL {{ ?x schema:description ?d . FILTER(LANG(?d) = "de") }}
          OPTIONAL {{ ?a schema:about ?x ; schema:isPartOf <https://de.wikipedia.org/> ; schema:name ?t }}
        }}"""):
            found[qid(b, "x")] = (b["l"]["value"], b.get("t", {}).get("value"), b.get("d", {}).get("value", ""))
    return found


def build_state(state, classes):
    with open(os.path.join(DATA, "gemeinden", f"{state}.json"), encoding="utf-8") as f:
        municipalities = json.load(f)
    rs_of = {m["RS"][:5] + m["RS"][9:]: m["RS"] for m in municipalities}
    counties = sorted({m["RS"][:5] for m in municipalities})

    best = {}  # (rs, kind) -> [(sitelinks, qid)]
    for kind in "pfs":
        rows = candidates(kind, state, counties)
        places = {}
        links = {}
        types = {}
        for b in rows:
            rs = rs_of.get(b["ags"]["value"])
            if not rs:
                continue
            x = qid(b, "x")
            places.setdefault(x, set()).add(rs)
            links[x] = int(b["n"]["value"])
            if "types" in b:
                types.setdefault(x, set()).update(t.rsplit("/", 1)[1] for t in b["types"]["value"].split())
        good, bad = classes[kind]
        for x, where in places.items():
            if kind != "p":
                if not types[x] & good or types[x] & bad:
                    continue
                if kind == "s" and len(where) > MAX_PLACES:
                    continue
            for rs in where:
                best.setdefault((rs, kind), []).append((links[x], x))
        print(f"  {kind}: {len(rows)} Treffer, {len(places)} verschiedene", flush=True)

    for key in best:
        best[key] = sorted(set(best[key]), reverse=True)[:KEEP * 2]
    info = details({x for entries in best.values() for _, x in entries})

    result = {}
    for (rs, kind), entries in sorted(best.items()):
        out = []
        for n, x in entries:
            if x not in info:
                continue  # no German label: too obscure here
            label, title, description = info[x]
            out.append([label, title or f"wd:{x}", description[:90], n])
            if len(out) == KEEP:
                break
        if out:
            result.setdefault(rs, {})[kind] = out
    return result


def main():
    states = sys.argv[1:] or [f"{n:02d}" for n in range(1, 17)]
    os.makedirs(OUT, exist_ok=True)
    print("Klassen laden …", flush=True)
    classes = {
        "p": (set(), set()),
        "f": (subclasses(COMPANY), subclasses(NOT_COMPANY)),
        "s": (subclasses(SIGHT), subclasses(NOT_SIGHT)),
    }
    for state in states:
        print(f"Land {state}", flush=True)
        result = build_state(state, classes)
        path = os.path.join(OUT, f"{state}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
        print(f"  {len(result)} Gemeinden mit Einträgen → {os.path.relpath(path, ROOT)} "
              f"({os.path.getsize(path) // 1024} KB)", flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
