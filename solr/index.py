"""Index the crawled collection (data/vehicles.jsonl) into Solr.

    python -m solr.index            # replace the whole index
    python -m solr.index --keep     # add / update without deleting first
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

from .config import CORE_URL

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "vehicles.jsonl"
BATCH = 200


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=DATA_FILE)
    parser.add_argument("--keep", action="store_true", help="do not delete the existing index first")
    args = parser.parse_args()

    if not args.file.exists():
        sys.exit(f"{args.file} not found. Run the crawler first: python -m crawler.run")
    with args.file.open(encoding="utf-8") as handle:
        documents = [json.loads(line) for line in handle if line.strip()]

    update = f"{CORE_URL}/update"
    try:
        if not args.keep:
            # committed on its own, so that a changed schema applies to a truly empty index
            requests.post(update, json={"delete": {"query": "*:*"}, "commit": {}}, timeout=60).raise_for_status()
        for start in range(0, len(documents), BATCH):
            response = requests.post(update, json=documents[start:start + BATCH], timeout=120)
            if response.status_code != 200:
                sys.exit(f"Solr rejected a batch: {response.text}")
        requests.post(update, json={"commit": {}}, timeout=120).raise_for_status()
    except requests.ConnectionError:
        sys.exit(f"Cannot reach Solr at {CORE_URL}. Is it running (docker compose up -d)?")

    count = requests.get(f"{CORE_URL}/select", params={"q": "*:*", "rows": 0}, timeout=30).json()["response"]["numFound"]
    print(f"Indexed {len(documents)} documents; the index now holds {count}.")


if __name__ == "__main__":
    main()
