# Film catalogue data

The catalogue is generated from Wikidata structured data. Wikidata structured data is CC0.
Each film retains its Wikidata Q-ID and a direct source link. The generated archive is
compressed JSON at `data/films.json.gz`.

## Coverage strategy

The build attempts to produce exactly 100,000 unique films from three candidate pools:

- 35,000 mainstream/visible anchors, using Wikidata sitelink count as a rough coverage proxy.
- 30,000 lower-visibility candidates with richer genre/company metadata to improve niche discovery.
- 35,000 breadth candidates selected across release decade, country, and genre strata.

Sitelinks are a visibility proxy, not a measure of quality or audience approval. The process
does not invent "cult classic", "underrated", or similar reputation tags. Reception starts as
`unassessed` until a separate evidence-backed review process can support a label.

## Build

Run the GitHub Actions workflow named **Build film catalogue** manually from the Actions tab,
or let its monthly schedule refresh the data. The workflow uses the Wikidata Query Service
with a descriptive User-Agent and pauses between requests. If it cannot collect 100,000
unique records, it fails instead of publishing a misleading partial catalogue.

## Attribution and reuse

- Wikidata structured data: CC0 — https://www.wikidata.org/wiki/Wikidata:Licensing
- Wikidata film properties: https://www.wikidata.org/wiki/Wikidata:WikiProject_Movies/Properties
- This project stores metadata and links, not copied Wikipedia article text or review excerpts.
- Wikipedia article content, if added in a future feature, must be attributed and reused under
  the applicable CC BY-SA terms. Individual media files have separate licenses.

## Data fields

Film ID, title, release year, genres, countries, production companies, directors, Wikidata URL,
Wikipedia URL, sitelink visibility proxy, and a reception evidence placeholder.
