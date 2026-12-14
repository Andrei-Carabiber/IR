# Car Rental Search

Information Retrieval course project (USI, 2026-27), topic 12 "Rent a car".
A search engine over rental vehicle pages from four providers: **SIXT**, **Hertz**, **Avis** and **Lurento**.

Carabiber Luca Andrei, Scoglio Matias, Siliprandi Gabriele

## What it does

- Searches vehicle model and category pages across the four websites, ranked by relevance.
- **Tabular results**: vehicle, matching text, website, category, gearbox, seats and bags, with a link to the original page.
- **Filtering**: search names and descriptions or vehicle names only; filter by website, vehicle category, transmission, fuel, page type, Hertz fleet country, minimum seats and minimum bags.
- **Snippets**: up to three lines of the matching passages with the query terms highlighted.
- **Automatic recommendation** (complex feature): "You may also like" under the results and "Similar vehicles" on every vehicle page, each with the reason it was recommended.

## Run it

Requirements: Python 3.11+, Docker.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt

docker compose up -d              # Solr on http://localhost:8983
python -m solr.setup_schema       # field types, fields, synonyms
python -m solr.index              # loads data/vehicles.jsonl
python -m webapp.app              # http://localhost:5000
```

The crawled collection is included as `data/vehicles.jsonl`, so crawling is optional:

```bash
python -m crawler.run             # all sites (Lurento alone takes about two hours, see below)
python -m crawler.run --sites sixt avis --limit 5    # small test crawl
```

## How it works

```
crawler/   ->  data/vehicles.jsonl  ->  solr/ (schema + indexing)  ->  webapp/ (Flask)
```

### Crawler (`crawler/`)

One shared crawler (`fetch.py`, `run.py`, `normalize.py`) with a module of rules per website in `crawler/sites/`.
It obeys `robots.txt` and crawl delays, identifies itself as a course project crawler, waits between requests
and caches raw pages in `data/cache/`, so the parsers can be re-run without downloading again.

| Website | Pages | Document |
|---|---|---|
| SIXT | fleet pages and vehicle category pages, from the sitemap | one per page |
| Avis | model, brand and car group pages, from the sitemap | one per page |
| Hertz | vehicle guide of 16 countries | one per vehicle; the same vehicle in several countries is merged |
| Lurento | luxury car model pages, from the sitemap | one per page |

Notes:

- hertz.com answers automated clients with a bot challenge, so the English vehicle guide on hertz.ie is used. It serves the fleet of every country.
- Lurento asks for 20 seconds between requests, which is why its crawl is slow.
- Live offers (prices, availability) are not collected: they depend on pickup location and dates.

Every document has a title, main text, the specifications as listed by the provider, source and URL.
Navigation, menus and booking forms are removed. For filtering, the crawler also normalises
`category` (ten shared categories, several per vehicle allowed), `transmission`, `fuel`, `seats`, `doors` and `bags`.
Categories come from the provider's own labels where they exist (Hertz class codes, Lurento type) and otherwise
from keywords in the title and description.

### Index (`solr/`)

Solr 9 in Docker, core `vehicles`. `setup_schema.py` defines everything through the Schema API:

- `text_rental`: English text with stop words and Porter stemming, plus query-time synonyms for rental vocabulary
  (`solr/synonyms.py`: luggage / bags / suitcase, SUV / 4x4 / crossover, ...).
- text fields `title`, `description`, `text`, `specs`; string fields for the filters; integer `seats`, `doors`, `bags`.

### Web application (`webapp/`)

Flask, server-rendered. `search.py` holds all Solr queries.

- Ranking: eDisMax over `title^4 make^3 category^3 specs^2 description^1.5 text`, with a phrase boost.
  A seat count in the query ("7 seater") boosts vehicles with at least that many seats.
- Short queries require every word to match. If that finds nothing ("bmw red"), the query is run again with
  optional words and the page says so.
- Filters use multi-select faceting: the counts of a filter ignore its own selection.
- Snippets come from Solr's unified highlighter.
- Recommendations: Solr's MoreLikeThis query picks the most characteristic terms (tf-idf) of a vehicle's title and
  text and searches for other documents that use them. Candidates in the same category, of the same make, with the
  same transmission or seat count get a bonus. Under a result list, the three top results are used as seeds and
  vehicles already on the page are left out. The interface shows what each recommendation shares with its seed.
