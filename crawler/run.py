"""Crawl the rental websites and write the collection as JSON Lines.

    python -m crawler.run                    # all sites
    python -m crawler.run --sites sixt avis  # some sites
    python -m crawler.run --limit 5          # small test crawl (5 pages per site)

Each site is written to data/<site>.jsonl; data/vehicles.jsonl is the merged
collection of every site crawled so far, which is what gets indexed in Solr.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from pathlib import Path

from .fetch import Fetcher
from .sites import SITES

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
log = logging.getLogger("crawler")


def crawl_site(key: str, fetcher: Fetcher, limit: int | None) -> list[dict]:
    site = SITES[key]
    urls = list(dict.fromkeys(site.urls(fetcher)))
    if limit:
        urls = urls[:limit]
    log.info("%s: %d pages to fetch", site.NAME, len(urls))

    documents: list[dict] = []
    for number, url in enumerate(urls, 1):
        html = fetcher.get(url)
        if not html:
            continue
        try:
            parsed = list(site.parse(url, html))
        except Exception:  # one odd page must not stop the crawl
            log.exception("could not parse %s", url)
            continue
        if not parsed:
            log.info("%s: nothing extracted from %s", site.NAME, url)
        documents.extend(parsed)
        if number % 25 == 0:
            log.info("%s: %d/%d pages", site.NAME, number, len(urls))

    # sites may merge their own repeated entries (Hertz: one car, many countries)
    if hasattr(site, "postprocess"):
        documents = site.postprocess(documents)

    # drop duplicates: same id, or same title and text under another URL
    unique: dict[str, dict] = {}
    seen_content: set[tuple[str, str]] = set()
    for doc in documents:
        content = (doc.get("title", ""), doc.get("text", ""))
        if doc["id"] in unique or content in seen_content:
            continue
        seen_content.add(content)
        unique[doc["id"]] = doc
    log.info("%s: %d documents (%d duplicates removed)", site.NAME, len(unique), len(documents) - len(unique))
    return list(unique.values())


def write_jsonl(path: Path, documents: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for doc in documents:
            handle.write(json.dumps(doc, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def report(documents: list[dict]) -> None:
    """Coverage of the fields used for filtering, per source."""
    by_source: dict[str, list[dict]] = {}
    for doc in documents:
        by_source.setdefault(doc["source"], []).append(doc)
    fields = ("category", "transmission", "seats", "bags", "fuel", "make")
    log.info("%-8s %5s  %s", "source", "docs", "  ".join(f"{field:>12}" for field in fields))
    for source, docs in sorted(by_source.items()):
        coverage = "  ".join(f"{sum(1 for doc in docs if doc.get(field)) / len(docs):>11.0%} " for field in fields)
        log.info("%-8s %5d  %s", source, len(docs), coverage)
    categories = Counter(category for doc in documents for category in doc.get("category", []))
    log.info("categories: %s", dict(categories.most_common()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sites", nargs="+", choices=list(SITES), default=list(SITES))
    parser.add_argument("--limit", type=int, help="fetch at most this many pages per site")
    parser.add_argument("--refresh", action="store_true", help="ignore cached pages and download again")
    parser.add_argument("--delay", type=float, default=1.5, help="seconds between requests to one host")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    fetcher = Fetcher(delay=args.delay, refresh=args.refresh)

    for key in args.sites:
        documents = crawl_site(key, fetcher, args.limit)
        write_jsonl(DATA_DIR / f"{key}.jsonl", documents)
        log.info("%s: wrote %d documents", SITES[key].NAME, len(documents))

    merged = [doc for key in SITES if (DATA_DIR / f"{key}.jsonl").exists()
              for doc in read_jsonl(DATA_DIR / f"{key}.jsonl")]
    write_jsonl(DATA_DIR / "vehicles.jsonl", merged)
    log.info("collection: %d documents in %s", len(merged), DATA_DIR / "vehicles.jsonl")
    report(merged)


if __name__ == "__main__":
    main()
