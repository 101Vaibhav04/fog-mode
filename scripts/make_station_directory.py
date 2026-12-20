"""Generate src/fogmode/data/stations.json, the all-India station directory.

Sources (all free to reuse):
  * datameet/railways stations.json (CC0): code, name, state, zone, location.
    https://github.com/datameet/railways
  * Wikidata (CC0): station code (P5696), English and Hindi names, location (P625),
    number of platform tracks (P1103).
  * Wikipedia infoboxes (CC BY-SA), only for the platform count of a short list of
    big stations that Wikidata has no count for. Each count keeps its source.

Platform counts are shown as "about N", with their source. Where no source has one,
the directory leaves it empty rather than guessing. No train data is stored here.

Run:  python scripts/make_station_directory.py
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "fogmode" / "data" / "stations.json"
UA = {"User-Agent": "fogmode-dev/0.1 (research script)"}
DATAMEET = "https://raw.githubusercontent.com/datameet/railways/master/stations.json"
SPARQL = "https://query.wikidata.org/sparql"
WIKI_API = "https://en.wikipedia.org/w/api.php"
MAX_PLATFORMS = 30  # no Indian station has more; bigger numbers in the sources are data errors

# Big stations whose platform count we look up on Wikipedia when Wikidata has none:
# the sample corridor first, then busy junctions travellers often change trains at.
WIKIPEDIA_CODES = [
    "LKO", "GKP", "CNB", "PRYJ", "LJN", "BSB", "DLI", "ANVT", "MAS", "MMCT", "BCT", "LTT", "SBC",
    "YPR", "ADI", "BPL", "NGP", "ET", "JHS", "AGC", "MTJ", "GWL", "PNBE", "DNR", "RNC", "BBS", "PURI",
    "VSKP", "TATA", "ASN", "GHY", "KYN", "TVC", "ERS", "CBE", "MDU", "UMB", "LDH", "ASR", "JAT", "BRC",
    "ST", "INDB", "JBP", "R", "BSP", "AII", "BKSC", "RJPB", "MFP", "SEE", "CPR", "BJU", "KIR", "MGS",
]


def get_json(url: str, params: dict[str, str] | None = None) -> object:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 10 * (attempt + 1))
    raise AssertionError("unreachable")


def nice_name(name: str) -> str:
    return name.title() if name.isupper() else name


def strip_suffix(label: str, suffixes: tuple[str, ...]) -> str:
    for s in suffixes:
        if label.lower().endswith(s.lower()):
            return label[: -len(s)].strip()
    return label.strip()


def leading_int(text: str) -> int | None:
    m = re.match(r"\s*(\d+)", text)
    return int(m.group(1)) if m else None


def wikidata() -> dict[str, dict]:
    q = """SELECT ?code ?itemLabel ?hi ?platforms ?coord ?article WHERE {
      ?item wdt:P5696 ?code .
      OPTIONAL { ?item wdt:P1103 ?platforms }
      OPTIONAL { ?item wdt:P625 ?coord }
      OPTIONAL { ?item rdfs:label ?hi FILTER(lang(?hi) = "hi") }
      OPTIONAL { ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
    }"""
    rows = get_json(SPARQL, {"query": q, "format": "json"})["results"]["bindings"]  # type: ignore[index]
    out: dict[str, dict] = {}
    for b in rows:
        code = b["code"]["value"].strip().upper()
        if not re.fullmatch(r"[A-Z]{1,6}", code):
            continue
        d = out.setdefault(code, {})
        v = lambda k, b=b: b.get(k, {}).get("value")  # noqa: E731
        label = v("itemLabel")
        if label and not re.fullmatch(r"Q\d+", label):
            d.setdefault("name", strip_suffix(label, (" railway station", " station")))
        if v("hi"):
            d.setdefault("name_hi", strip_suffix(v("hi"), (" रेलवे स्टेशन", " स्टेशन")))
        if v("platforms"):
            n = leading_int(v("platforms"))
            if n and n <= MAX_PLATFORMS:
                d.setdefault("platforms", n)
        if v("coord"):
            m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", v("coord"))
            if m:
                d.setdefault("lng", float(m.group(1)))
                d.setdefault("lat", float(m.group(2)))
        if v("article"):
            d.setdefault("article", urllib.parse.unquote(v("article").rsplit("/", 1)[-1]))
    return out


def wikipedia_platforms(title: str) -> int | None:
    data = get_json(WIKI_API, {"action": "parse", "page": title, "prop": "wikitext", "section": "0",
                               "format": "json", "redirects": "1"})
    text = data.get("parse", {}).get("wikitext", {}).get("*", "")  # type: ignore[union-attr]
    m = re.search(r"\|\s*platforms?\s*=\s*([^\n|]*)", text)
    n = leading_int(m.group(1)) if m else None
    return n if n and n <= MAX_PLATFORMS else None


def main() -> None:
    dm = get_json(DATAMEET)["features"]  # type: ignore[index]
    wd = wikidata()
    stations: dict[str, list] = {}
    for f in dm:
        p = f["properties"]
        code = (p.get("code") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{1,6}", code):
            continue
        geo = (f.get("geometry") or {}).get("coordinates") or [None, None]
        w = wd.get(code, {})
        lat, lng = w.get("lat", geo[1]), w.get("lng", geo[0])
        stations[code] = [
            w.get("name") or nice_name(p.get("name") or code), w.get("name_hi"), p.get("state"), p.get("zone"),
            round(lat, 4) if lat is not None else None, round(lng, 4) if lng is not None else None,
            w.get("platforms"), "Wikidata" if w.get("platforms") else None,
        ]
    for code, w in wd.items():  # stations Wikidata knows but datameet (2016) does not
        if code not in stations and w.get("name"):
            lat, lng = w.get("lat"), w.get("lng")
            stations[code] = [w["name"], w.get("name_hi"), None, None,
                              round(lat, 4) if lat is not None else None, round(lng, 4) if lng is not None else None,
                              w.get("platforms"), "Wikidata" if w.get("platforms") else None]
    for code in WIKIPEDIA_CODES:
        row, title = stations.get(code), wd.get(code, {}).get("article")
        if row and row[6] is None and title:
            try:
                n = wikipedia_platforms(title)
            except urllib.error.HTTPError as e:
                print(f"Wikipedia skipped for {code}: {e}")
                n = None
            if n:
                row[6], row[7] = n, "Wikipedia"
            time.sleep(2)
    doc = {
        "fields": ["name", "name_hi", "state", "zone", "lat", "lng", "platforms", "platforms_source"],
        "sources": "Station list: datameet/railways (CC0) and Wikidata (CC0). Platform counts: Wikidata (CC0) "
                   "or Wikipedia (CC BY-SA), where they have one.",
        "stations": dict(sorted(stations.items())),
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    counted = sum(1 for r in stations.values() if r[6])
    print(f"{len(stations)} stations, {counted} with a platform count -> {OUT}")


if __name__ == "__main__":
    main()
