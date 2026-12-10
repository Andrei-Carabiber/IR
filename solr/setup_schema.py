"""Define the schema of the "vehicles" core through Solr's Schema API.

    python -m solr.setup_schema

Safe to run again: existing field types and fields are replaced, not duplicated.
"""

from __future__ import annotations

import sys

import requests

from .config import CORE, CORE_URL, SOLR_URL
from .synonyms import SYNONYM_GROUPS

SYNONYM_RESOURCE = "rental"

# English text: lower-cased, stop words removed, possessives stripped, Porter
# stemming. At query time rental synonyms are expanded first.
TEXT_TYPE = {
    "name": "text_rental",
    "class": "solr.TextField",
    "positionIncrementGap": "100",
    "indexAnalyzer": {
        "tokenizer": {"class": "solr.StandardTokenizerFactory"},
        "filters": [
            {"class": "solr.LowerCaseFilterFactory"},
            {"class": "solr.StopFilterFactory", "ignoreCase": "true", "words": "lang/stopwords_en.txt"},
            {"class": "solr.EnglishPossessiveFilterFactory"},
            {"class": "solr.PorterStemFilterFactory"},
        ],
    },
    "queryAnalyzer": {
        "tokenizer": {"class": "solr.StandardTokenizerFactory"},
        "filters": [
            {"class": "solr.LowerCaseFilterFactory"},
            {"class": "solr.ManagedSynonymGraphFilterFactory", "managed": SYNONYM_RESOURCE},
            {"class": "solr.StopFilterFactory", "ignoreCase": "true", "words": "lang/stopwords_en.txt"},
            {"class": "solr.EnglishPossessiveFilterFactory"},
            {"class": "solr.PorterStemFilterFactory"},
        ],
    },
}

TEXT = {"type": "text_rental", "indexed": True, "stored": True}
FACET = {"type": "string", "indexed": True, "stored": True, "docValues": True}
NUMBER = {"type": "pint", "indexed": True, "stored": True, "docValues": True}

FIELDS = [
    # searched text
    {"name": "title", **TEXT},
    {"name": "description", **TEXT},
    # term vectors (with positions and offsets) serve MoreLikeThis (recommendations) and highlighting
    {"name": "text", **TEXT, "termVectors": True, "termPositions": True, "termOffsets": True},
    {"name": "specs", **TEXT, "multiValued": True},
    {"name": "make_text", **TEXT, "stored": False},
    {"name": "category_text", **TEXT, "stored": False, "multiValued": True},
    # filters / facets
    {"name": "source", **FACET},
    {"name": "doc_type", **FACET},
    {"name": "category", **FACET, "multiValued": True},
    {"name": "transmission", **FACET},
    {"name": "fuel", **FACET},
    {"name": "make", **FACET},
    {"name": "model", **FACET},
    {"name": "country", **FACET, "multiValued": True},
    {"name": "seats", **NUMBER},
    {"name": "doors", **NUMBER},
    {"name": "bags", **NUMBER},
    # display only
    {"name": "url", "type": "string", "indexed": False, "stored": True},
    {"name": "image", "type": "string", "indexed": False, "stored": True},
]

COPY_FIELDS = [
    {"source": "make", "dest": "make_text"},
    {"source": "category", "dest": "category_text"},
]


def schema(command: dict) -> None:
    response = requests.post(f"{CORE_URL}/schema", json=command, timeout=60)
    if response.status_code != 200:
        sys.exit(f"Schema API error for {list(command)[0]}: {response.text}")


def main() -> None:
    try:
        current = requests.get(f"{CORE_URL}/schema", timeout=30).json()["schema"]
    except (requests.RequestException, KeyError, ValueError):
        sys.exit(f"Cannot reach the '{CORE}' core at {SOLR_URL}. Is Solr running (docker compose up -d)?")

    # synonyms are a "managed resource": stored in Solr, editable without touching files
    synonyms = {term: [other for other in group if other != term] for group in SYNONYM_GROUPS for term in group}
    existing_types = {field_type["name"] for field_type in current["fieldTypes"]}
    schema({("replace-field-type" if "text_rental" in existing_types else "add-field-type"): TEXT_TYPE})
    response = requests.put(f"{CORE_URL}/schema/analysis/synonyms/{SYNONYM_RESOURCE}", json=synonyms, timeout=60)
    response.raise_for_status()

    existing_fields = {field["name"] for field in current["fields"]}
    for field in FIELDS:
        schema({("replace-field" if field["name"] in existing_fields else "add-field"): field})

    existing_copies = {(copy["source"], copy["dest"]) for copy in current["copyFields"]}
    for copy in COPY_FIELDS:
        if (copy["source"], copy["dest"]) not in existing_copies:
            schema({"add-copy-field": copy})

    # reload so the analyzer picks up the synonyms
    requests.get(f"{SOLR_URL}/admin/cores", params={"action": "RELOAD", "core": CORE}, timeout=120).raise_for_status()
    print(f"Schema ready: {len(FIELDS)} fields, {len(SYNONYM_GROUPS)} synonym groups.")


if __name__ == "__main__":
    main()
