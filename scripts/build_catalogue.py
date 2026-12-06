#!/usr/bin/env python3
"""Build a balanced 100,000-film catalogue from Wikidata.

Wikidata facts are CC0. This script stores identifiers and short factual fields,
not Wikipedia article prose or review text. Reception labels are deliberately
left unassessed until supported by reliable, attributable sources.
"""
import gzip, json, os, random, re, sys, time
from collections import defaultdict
from datetime import datetime, timezone
import requests

ENDPOINT = "https://query-next.wikidata.org/sparql"
TARGET = 100_000
PAGE_SIZE = 500
USER_AGENT = "BradysSelectionMovieFinder/1.0 (public educational film catalogue; contact via GitHub repository)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"})

def query_page(offset, limit, order):
    query = f"""
    SELECT ?film ?filmLabel ?date ?sitelinks ?tmdbId
      (GROUP_CONCAT(DISTINCT ?genreLabel; separator="|") AS ?genres)
      (GROUP_CONCAT(DISTINCT ?countryLabel; separator="|") AS ?countries)
      (GROUP_CONCAT(DISTINCT ?companyLabel; separator="|") AS ?companies)
      (GROUP_CONCAT(DISTINCT ?directorLabel; separator="|") AS ?directors)
    WHERE {{
      ?film wdt:P31/wdt:P279* wd:Q11424;
            wdt:P577 ?date;
            wikibase:sitelinks ?sitelinks.
      OPTIONAL {{ ?film wdt:P4947 ?tmdbId. }}
      OPTIONAL {{ ?film wdt:P136 ?genre. ?genre rdfs:label ?genreLabel. FILTER(LANG(?genreLabel)="en") }}
      OPTIONAL {{ ?film wdt:P495 ?country. ?country rdfs:label ?countryLabel. FILTER(LANG(?countryLabel)="en") }}
      OPTIONAL {{ ?film wdt:P272 ?company. ?company rdfs:label ?companyLabel. FILTER(LANG(?companyLabel)="en") }}
      OPTIONAL {{ ?film wdt:P57 ?director. ?director rdfs:label ?directorLabel. FILTER(LANG(?directorLabel)="en") }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
      FILTER(YEAR(?date) >= 1880 && YEAR(?date) <= 2035)
    }}
    GROUP BY ?film ?filmLabel ?date ?sitelinks ?tmdbId
    ORDER BY {order}
    LIMIT {limit} OFFSET {offset}
    """
    for attempt in range(8):
        try:
            response = SESSION.post(ENDPOINT, data={"query": query}, timeout=90)
            if response.status_code == 429:
                wait = int(response.headers.get("Retry-After", "30"))
                print(f"Rate limited; waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response.json()["results"]["bindings"]
        except Exception as exc:
            wait = min(90, 5 * (attempt + 1))
            print(f"Query retry {attempt + 1}/8 after error: {exc}; waiting {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"Wikidata query failed at offset {offset}")

def split_values(value):
    return sorted({x.strip() for x in (value or "").split("|") if x.strip()})

def infer_subgenres(genres):
    rules = {
        "Slasher": ["slasher"],
        "Psychological": ["psychological thriller", "psychological horror"],
        "Supernatural": ["supernatural"],
        "Found Footage": ["found footage"],
        "Body Horror": ["body horror"],
        "Creature Feature": ["monster movie", "creature film", "kaiju"],
        "Folk Horror": ["folk horror"],
        "Cosmic Horror": ["cosmic horror", "lovecraftian"],
    }
    lowered = [g.casefold() for g in genres]
    return [label for label, needles in rules.items() if any(n in g for g in lowered for n in needles)]

def parse(row):
    uri = row["film"]["value"]
    qid = uri.rsplit("/", 1)[-1]
    title = row.get("filmLabel", {}).get("value", "").strip()
    date = row.get("date", {}).get("value", "")[:10]
    if not title or not re.fullmatch(r"Q[0-9]+", qid):
        return None
    try:
        year = int(date[:4])
    except Exception:
        return None
    return {
        "id": qid,
        "title": title,
        "year": year,
        "tmdb_id": int(row["tmdbId"]["value"]) if row.get("tmdbId", {}).get("value", "").isdigit() else None,
        "genres": split_values(row.get("genres", {}).get("value", "")),
        "subgenres": infer_subgenres(split_values(row.get("genres", {}).get("value", ""))),
        "countries": split_values(row.get("countries", {}).get("value", "")),
        "production_companies": split_values(row.get("companies", {}).get("value", "")),
        "directors": split_values(row.get("directors", {}).get("value", "")),
        "wikidata_url": f"https://www.wikidata.org/wiki/{qid}",
        "wikipedia_url": f"https://en.wikipedia.org/wiki/{requests.utils.quote(title.replace(' ', '_'))}",
        "sitelinks": int(float(row.get("sitelinks", {}).get("value", 0))),
        "reception": {
            "status": "unassessed",
            "tags": [],
            "evidence": [],
            "note": "No public-perception label assigned without checked, attributable sources."
        }
    }

def collect(pool_name, order, count):
    records = {}
    offset = 0
    while len(records) < count:
        rows = query_page(offset, PAGE_SIZE, order)
        if not rows:
            break
        for row in rows:
            film = parse(row)
            if film:
                records[film["id"]] = film
        offset += PAGE_SIZE
        print(f"{pool_name}: {len(records):,}/{count:,}", flush=True)
        time.sleep(2.0)
    return list(records.values())

def balanced_select(popular, niche, broad):
    chosen = {}
    def add(pool, amount, key):
        candidates = sorted(pool, key=key, reverse=True)
        added = 0
        for film in candidates:
            if film["id"] in chosen:
                continue
            chosen[film["id"]] = film
            added += 1
            if added >= amount or len(chosen) >= TARGET:
                return
    # Mainstream anchors: high sitelink counts (a rough visibility proxy, not quality).
    add(popular, 35_000, lambda f: f["sitelinks"])
    # Niche discoveries: lower visibility, but richer genre/company metadata.
    niche_candidates = sorted(
        niche,
        key=lambda f: (len(f["genres"]) + len(f["production_companies"]), -f["sitelinks"]),
        reverse=True
    )
    add(niche_candidates, 30_000, lambda f: (len(f["genres"]) + len(f["production_companies"]), -f["sitelinks"]))
    # Broad pool: promote year/country/genre coverage before filling remaining slots.
    strata = defaultdict(list)
    for film in broad:
        decade = (film["year"] // 10) * 10
        country = film["countries"][0] if film["countries"] else "Unknown"
        genre = film["genres"][0] if film["genres"] else "Unclassified"
        strata[(decade, country, genre)].append(film)
    for bucket in strata.values():
        bucket.sort(key=lambda f: (f["sitelinks"], f["id"]), reverse=True)
    while len(chosen) < TARGET:
        progressed = False
        for bucket in strata.values():
            while bucket:
                film = bucket.pop()
                if film["id"] not in chosen:
                    chosen[film["id"]] = film
                    progressed = True
                    break
            if len(chosen) >= TARGET:
                break
        if not progressed:
            break
    if len(chosen) < TARGET:
        raise RuntimeError(f"Only {len(chosen):,} unique films collected; refusing to claim a 100,000-film build.")
    result = list(chosen.values())[:TARGET]
    # Remove selection-only proxy from the public schema; preserve it as a separate field.
    for film in result:
        film["wikidata_sitelinks"] = film.pop("sitelinks")
    return sorted(result, key=lambda f: (f["year"], f["title"].casefold()))

def main():
    os.makedirs("data", exist_ok=True)
    popular = collect("popular", "DESC(?sitelinks) ?film", 55_000)
    niche = collect("niche", "?sitelinks ?film", 55_000)
    broad = collect("broad", "?film", 55_000)
    films = balanced_select(popular, niche, broad)
    tmdb_id_count = sum(1 for film in films if film.get("tmdb_id"))
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tmdb_id_count": tmdb_id_count,
        "tmdb_id_coverage_percent": round(tmdb_id_count / len(films) * 100, 2),
        "target_count": TARGET,
        "actual_count": len(films),
        "selection_method": {
            "mainstream": "Visibility proxy: Wikidata sitelink count",
            "niche": "Lower visibility plus richer genre/production metadata",
            "breadth": "Stratified across release decade, country, and genre",
            "warning": "Sitelinks are a coverage/visibility proxy, not a popularity or quality rating."
        },
        "source": "Wikidata Query Service; structured data is CC0",
        "films": films
    }
    with gzip.open("data/films.json.gz", "wt", encoding="utf-8", compresslevel=9) as out:
        json.dump(payload, out, ensure_ascii=False, separators=(",", ":"))
    with open("data/catalogue-manifest.json", "w", encoding="utf-8") as out:
        json.dump({k:v for k,v in payload.items() if k != "films"}, out, ensure_ascii=False, indent=2)
    print(f"Built {len(films):,} films", flush=True)

if __name__ == "__main__":
    main()
