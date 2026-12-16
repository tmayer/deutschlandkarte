"""Collects what each municipality is known for: people, companies, sights.

    python3 werkzeuge/bekannt.py           # all states
    python3 werkzeuge/bekannt.py 03 09     # only these states
    python3 werkzeuge/bekannt.py --ortsteile [03 …]  # only the Ortsteile

Source: Wikidata (CC0), queried at https://query.wikidata.org/. No key and no
AI involved; the script only needs the standard library and network access.

For every municipality (matched by its official key, Wikidata P439):
  p  people born there (P19, also in one of its parts)
  f  companies and brands with their seat there or founded there (P159, P740)
  s  sights located there (P131, also in one of its parts)
  e  historical events that took place there (P276, P1071, P131, also in a
     building or part of the place), with their year
  o  its parts (villages, quarters) that have a German Wikipedia article

Items are ranked by the number of Wikipedia language versions (sitelinks), a
rough but robust measure of how well known something is. Items down to a
single sitelink count, so small places get entries too, but those without a
German article are left out unless they are well known. The top entries per
municipality go to daten/bekannt/NN.json as

    {"<RS>": {"p": [[name, link, description, sitelinks], ...], "f": ..., "s": ..., "e": ...,
              "o": [[name, title], ...]}}

where link is the title of the German Wikipedia article or "wd:Q…" when there
is none; events carry their year as a fifth value. The map adds them up for counties and states. Run it again after
vg25_bauen.mjs when municipalities change.
"""

import http.client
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
MIN_LINKS = {"p": 1, "f": 1, "s": 1, "e": 2}
# Below this many sitelinks an item needs a German Wikipedia article.
NEED_ARTICLE = 3
MAX_PARTS = 150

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
EVENT = [
    "Q13418847", "Q178561", "Q188055", "Q124734",  # historical event, battle, siege, rebellion
    "Q25906438", "Q10931", "Q350604", "Q645883",  # coup attempt, revolution, armed conflict, military operation
    "Q2223653", "Q3199915", "Q177716", "Q188494",  # terrorist attack, massacre, pogrom, witch hunt
    "Q2380335", "Q678146",  # air raid, bombing
    "Q3839081", "Q171558", "Q179057", "Q8068",  # disaster, accident, explosion, flood
    "Q168983", "Q838718", "Q327541",  # fire, city fire, arson
    "Q131569", "Q321839",  # treaty, agreement
    "Q2761147", "Q10551516", "Q111161", "Q209715",  # meeting, council, synod, coronation
    "Q273120", "Q175331", "Q49776", "Q273976",  # protest, demonstration, strike, blockade
    "Q2334719", "Q1301203", "Q10843872",  # legal case, trials
]
NOT_EVENT = [
    "Q13406554", "Q16510064",  # sports event, sports competition
    "Q40231", "Q132241",  # election, festival
]
PART = ["Q486972", "Q15284"]  # human settlement, municipality (see below)
# deserted settlement, Wüstung, concentration camp. Municipalities are kept:
# the former ones are Ortsteile now (Lippertsreute, part of Überlingen since
# 1975, or Untersiggingen, typed "Gemeinde"); today's carry their own key
# (P439) and are left out by that.
NOT_PART = ["Q1747689", "Q350895", "Q152081"]
# A sight or event listed in more places than this is a region, not a sight of the place.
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
        except (OSError, http.client.HTTPException, json.JSONDecodeError):  # URLError, timeouts, cut-off answers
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
    "e": """SELECT ?ags ?x ?n (GROUP_CONCAT(DISTINCT ?type) AS ?types) WHERE {{
      ?m wdt:P439 ?ags . FILTER(STRSTARTS(?ags, "{prefix}"))
      ?x (wdt:P276|wdt:P1071|wdt:P131)/wdt:P131?/wdt:P131? ?m ; wikibase:sitelinks ?n .
      FILTER(?n >= {min})
      ?x wdt:P31 ?type .
    }} GROUP BY ?ags ?x ?n""",
}


PARTS = """SELECT ?ags ?x ?t ?n (GROUP_CONCAT(DISTINCT ?type) AS ?types) (GROUP_CONCAT(DISTINCT ?own) AS ?owns) WHERE {{
  ?m wdt:P439 ?ags . FILTER(STRSTARTS(?ags, "{prefix}"))
  ?x wdt:P131 ?m ; wdt:P31 ?type ; wikibase:sitelinks ?n .
  OPTIONAL {{ ?x wdt:P439 ?own }}
  ?a schema:about ?x ; schema:isPartOf <https://de.wikipedia.org/> ; schema:name ?t .
}} GROUP BY ?ags ?x ?t ?n"""


def parts(prefix, counties, rs_of, classes):
    """Villages and quarters with a German article, best known first."""
    try:
        rows = sparql(PARTS.format(prefix=prefix), tries=2)
    except TimeoutError:
        rows = [b for county in counties for b in sparql(PARTS.format(prefix=county))]
    good, bad = classes
    found = {}
    for b in rows:
        rs = rs_of.get(b["ags"]["value"])
        types = {t.rsplit("/", 1)[1] for t in b["types"]["value"].split()}
        if not rs or not types & good or types & bad:
            continue
        # A municipality of today is no Ortsteil; a former one may still
        # carry its old key.
        if any(own in rs_of for own in b["owns"]["value"].split()):
            continue
        title = b["t"]["value"]
        # "Dühren (Sinsheim)" → "Dühren"
        name = title.split(" (")[0]
        found.setdefault(rs, {})[title] = (int(b["n"]["value"]), name)
    return {rs: [[name, title] for title, (n, name) in sorted(items.items(), key=lambda i: (-i[1][0], i[1][1]))][:MAX_PARTS]
            for rs, items in found.items()}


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


def years(ids):
    """Year of each event: when it happened, or when it began."""
    found = {}
    ids = sorted(ids)
    for start in range(0, len(ids), 150):
        values = " ".join(f"wd:{i}" for i in ids[start:start + 150])
        for b in sparql(f"""SELECT ?x (MIN(YEAR(?date)) AS ?year) WHERE {{
          VALUES ?x {{ {values} }}
          ?x wdt:P585|wdt:P580|wdt:P571 ?date .
        }} GROUP BY ?x"""):
            if "year" in b:
                found[qid(b, "x")] = int(b["year"]["value"])
    return found


def birth_places(ids):
    """For each person: {official key of a municipality: [names of places there]}."""
    found = {}
    ids = sorted(ids)
    for start in range(0, len(ids), 150):
        values = " ".join(f"wd:{i}" for i in ids[start:start + 150])
        for b in sparql(f"""SELECT ?x ?bl ?ags WHERE {{
          VALUES ?x {{ {values} }}
          ?x wdt:P19 ?b . ?b rdfs:label ?bl . FILTER(LANG(?bl) = "de")
          {{ ?b wdt:P439 ?ags }} UNION {{ ?b wdt:P131 ?m . ?m wdt:P439 ?ags }}
        }}"""):
            found.setdefault(qid(b, "x"), {}).setdefault(b["ags"]["value"], []).append(b["bl"]["value"])
    return found


def wikipedia_intros(titles):
    """Plain-text intro of German Wikipedia articles, 20 per request."""
    found = {}
    titles = sorted(titles)
    for start in range(0, len(titles), 20):
        query = urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": 20,
            "redirects": 1, "format": "json", "titles": "|".join(titles[start:start + 20])})
        request = urllib.request.Request(f"https://de.wikipedia.org/w/api.php?{query}", headers={"User-Agent": AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.load(response)["query"]
        except (OSError, http.client.HTTPException, json.JSONDecodeError, KeyError):
            continue
        back = {r["to"]: r["from"] for r in data.get("normalized", []) + data.get("redirects", [])}
        for page in data.get("pages", {}).values():
            title = page.get("title", "")
            found[back.get(title, title)] = page.get("extract", "")
    return found


def true_birth_places(people, info):
    """Keys of the municipalities a person was really born in.

    Some people have two birth places in Wikidata, one of them wrong
    (Genscher: Reideburg and Regensburg). The first sentence of the German
    Wikipedia article settles it: "(* 21. März 1927 in Reideburg; …)".
    Only people whose places lie in different municipalities are checked;
    if the article names none or all of them, all stay.
    """
    places = birth_places(people)
    unclear = {x: by_key for x, by_key in places.items() if len(by_key) > 1 and info.get(x, (0, None))[1]}
    intros = wikipedia_intros({info[x][1] for x in unclear})
    result = {}
    for x, by_key in unclear.items():
        text = intros.get(info[x][1], "")
        star = text.find("*")
        if star < 0:
            continue
        birth = text[star:star + 160].split(";")[0].split("†")[0]
        named = {key for key, names in by_key.items()
                 if any(name.split(" (")[0] in birth for name in names)}
        if named and named != set(by_key):
            result[x] = named
    return result


def build_state(state, classes):
    with open(os.path.join(DATA, "gemeinden", f"{state}.json"), encoding="utf-8") as f:
        municipalities = json.load(f)
    rs_of = {m["RS"][:5] + m["RS"][9:]: m["RS"] for m in municipalities}
    counties = sorted({m["RS"][:5] for m in municipalities})

    best = {}  # (rs, kind) -> [(sitelinks, qid)]
    for kind in "pfse":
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
                if kind in "se" and len(where) > MAX_PLACES:
                    continue
            for rs in where:
                best.setdefault((rs, kind), []).append((links[x], x))
        print(f"  {kind}: {len(rows)} Treffer, {len(places)} verschiedene", flush=True)

    for key in best:
        best[key] = sorted(set(best[key]), reverse=True)[:KEEP * 2]
    info = details({x for entries in best.values() for _, x in entries})

    people = {x for (rs, kind), entries in best.items() if kind == "p" for _, x in entries}
    born = true_birth_places(people, info)
    dropped = 0
    for (rs, kind), entries in best.items():
        if kind == "p":
            keep = [(n, x) for n, x in entries if x not in born or rs[:5] + rs[9:] in born[x]]
            dropped += len(entries) - len(keep)
            entries[:] = keep
    year = years({x for (rs, kind), entries in best.items() if kind == "e" for _, x in entries})
    print(f"  {len(born)} Personen mit widersprüchlichem Geburtsort geklärt, {dropped} Einträge entfernt", flush=True)

    result = {}
    for (rs, kind), entries in sorted(best.items()):
        out = []
        for n, x in entries:
            if x not in info:
                continue  # no German label: too obscure here
            label, title, description = info[x]
            if not title and n < NEED_ARTICLE:
                continue
            out.append([label, title or f"wd:{x}", description[:90], n])
            if kind == "e" and x in year:
                out[-1].append(year[x])
            if len(out) == KEEP:
                break
        if out:
            result.setdefault(rs, {})[kind] = out
    for rs, found in parts(state, counties, rs_of, classes["o"]).items():
        result.setdefault(rs, {})["o"] = found
    print(f"  o: {sum('o' in e for e in result.values())} Gemeinden mit Ortsteilen", flush=True)
    return result


def main():
    args = sys.argv[1:]
    only_parts = "--ortsteile" in args
    states = [a for a in args if a != "--ortsteile"] or [f"{n:02d}" for n in range(1, 17)]
    os.makedirs(OUT, exist_ok=True)
    print("Klassen laden …", flush=True)
    classes = {
        "p": (set(), set()),
        "f": (subclasses(COMPANY), subclasses(NOT_COMPANY)),
        "s": (subclasses(SIGHT), subclasses(NOT_SIGHT)),
        "e": (subclasses(EVENT), subclasses(NOT_EVENT)),
        "o": (subclasses(PART), subclasses(NOT_PART)),
    }
    for state in states:
        if only_parts:
            print(f"Land {state}: Ortsteile", flush=True)
            path = os.path.join(OUT, f"{state}.json")
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
            with open(os.path.join(DATA, "gemeinden", f"{state}.json"), encoding="utf-8") as f:
                municipalities = json.load(f)
            rs_of = {m["RS"][:5] + m["RS"][9:]: m["RS"] for m in municipalities}
            counties = sorted({m["RS"][:5] for m in municipalities})
            for entry in result.values():
                entry.pop("o", None)
            for rs, found in parts(state, counties, rs_of, classes["o"]).items():
                result.setdefault(rs, {})["o"] = found
            result = {rs: entry for rs, entry in result.items() if entry}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
            print(f"  {sum('o' in e for e in result.values())} Gemeinden mit Ortsteilen", flush=True)
            time.sleep(2)
            continue
        print(f"Land {state}", flush=True)
        result = build_state(state, classes)
        path = os.path.join(OUT, f"{state}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
        print(f"  {len(result)} Gemeinden mit Einträgen → {os.path.relpath(path, ROOT)} "
              f"({os.path.getsize(path) // 1024} KB)", flush=True)
        time.sleep(2)
    print("Suchindex der Ortsteile: python3 werkzeuge/ortsteile.py", flush=True)


if __name__ == "__main__":
    main()
