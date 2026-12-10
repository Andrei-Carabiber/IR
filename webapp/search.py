"""Everything the web application asks of Solr: search, lookup, recommendations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import requests

from solr.config import CORE_URL

PAGE_SIZE = 20

# Filters shown in the sidebar: (request parameter / Solr field, label)
FACETS = [
    ("source", "Website"),
    ("category", "Vehicle category"),
    ("transmission", "Transmission"),
    ("fuel", "Fuel"),
    ("doc_type", "Page type"),
    ("country", "Hertz fleet country"),
]
FACET_VALUE_LABELS = {"model": "Vehicle model", "category": "Category / brand page"}

SORTS = {
    "relevance": ("Relevance", "score desc"),
    "seats": ("Most seats", "seats desc, score desc"),
    "bags": ("Most luggage", "bags desc, score desc"),
}

# Where a query is matched, and how much each field counts.
QUERY_FIELDS = {
    "all": "title^4 make_text^3 category_text^3 specs^2 description^1.5 text",
    "title": "title",
}

RESULT_FIELDS = "id,title,url,source,doc_type,category,transmission,fuel,seats,bags,doors,country,image,description"


class SolrError(RuntimeError):
    pass


@dataclass
class SearchResult:
    total: int = 0
    documents: list[dict] = field(default_factory=list)
    facets: dict[str, list[tuple[str, int]]] = field(default_factory=dict)
    relaxed: bool = False  # no document had all the query words, so some were made optional


def solr(handler: str, params: dict) -> dict:
    try:
        response = requests.get(f"{CORE_URL}/{handler}", params={**params, "wt": "json"}, timeout=20)
    except requests.RequestException as error:
        raise SolrError("The search engine is not reachable. Is Solr running?") from error
    if response.status_code != 200:
        raise SolrError(f"Solr returned an error ({response.status_code}).")
    return response.json()


def quote(value: str) -> str:
    """A value as a quoted Solr term."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def clean_query(query: str) -> str:
    """Keep the words of the user's query, drop query-syntax characters."""
    return re.sub(r"\s+", " ", re.sub(r'[+\-!(){}\[\]^"~*?:\\/|&]', " ", query)).strip()


def search(query: str, *, mode: str = "all", filters: dict[str, list[str]] | None = None,
           min_seats: int | None = None, min_bags: int | None = None,
           sort: str = "relevance", page: int = 1) -> SearchResult:
    filters = filters or {}
    words = clean_query(query)
    params: dict = {
        "q": words or "*:*",
        "defType": "edismax" if words else "lucene",
        "qf": QUERY_FIELDS.get(mode, QUERY_FIELDS["all"]),
        "pf": "title^4 text^1.5",  # query words that appear as a phrase count more
        "mm": "2<75%",  # 1-2 words: all must match; longer queries: three quarters
        "tie": "0.1",
        "fl": RESULT_FIELDS,
        "rows": PAGE_SIZE,
        "start": (max(page, 1) - 1) * PAGE_SIZE,
        "sort": SORTS.get(sort, SORTS["relevance"])[1],
        # filters
        "fq": [],
        "facet": "true",
        "facet.mincount": 1,
        "facet.limit": 30,
        # each facet ignores its own filter, so its other values stay selectable
        "facet.field": [f"{{!ex={name}}}{name}" for name, _ in FACETS],
        # snippets
        "hl": "true",
        "hl.method": "unified",
        "hl.fl": "text,specs,description",
        "hl.snippets": 2,
        "hl.fragsize": 140,
        "hl.tag.pre": "<mark>",
        "hl.tag.post": "</mark>",
        "hl.encoder": "html",
        "hl.requireFieldMatch": "false",
    }
    if not words:
        params["sort"] = "doc_type desc, source asc" if sort == "relevance" else params["sort"]

    # "7 seater", "5 seats", "4 passengers": prefer vehicles with at least that many seats
    seats_in_query = re.search(r"\b(\d{1,2})[ -]?(?:seater|seats?|passengers?|people|persons?)\b", words.lower())
    if seats_in_query:
        params["bq"] = f"seats:[{int(seats_in_query.group(1))} TO *]^6"

    for name, _ in FACETS:
        values = filters.get(name)
        if values:
            params["fq"].append(f"{{!tag={name}}}{name}:({' OR '.join(quote(value) for value in values)})")
    if min_seats:
        params["fq"].append(f"seats:[{int(min_seats)} TO *]")
    if min_bags:
        params["fq"].append(f"bags:[{int(min_bags)} TO *]")

    data = solr("select", params)
    relaxed = False
    if data["response"]["numFound"] == 0 and len(words.split()) > 1:
        # No document contains all the words ("bmw red"): ask again with every
        # word optional. Documents matching more of the words still rank first.
        data = solr("select", {**params, "mm": "1"})
        relaxed = data["response"]["numFound"] > 0
    highlighting = data.get("highlighting", {})
    documents = data["response"]["docs"]
    for doc in documents:
        doc["snippet"] = snippet(highlighting.get(doc["id"], {}), doc)

    facets: dict[str, list[tuple[str, int]]] = {}
    for name, counts in data.get("facet_counts", {}).get("facet_fields", {}).items():
        facets[name] = list(zip(counts[::2], counts[1::2]))
    return SearchResult(total=data["response"]["numFound"], documents=documents, facets=facets, relaxed=relaxed)


def snippet(highlights: dict, doc: dict) -> str:
    """Up to two highlighted passages (HTML-escaped by Solr, <mark> around matches)."""
    passages: list[str] = []
    for field_name in ("text", "description", "specs"):
        for passage in highlights.get(field_name, []):
            passage = passage.strip()
            if "<mark>" in passage and passage not in passages:
                passages.append(passage)
        if passages:
            break  # the other fields repeat what the main text says
    if passages:
        return " … ".join(passages[:2])
    return ""


def get(doc_id: str) -> dict | None:
    data = solr("select", {"q": f"id:{quote(doc_id)}", "rows": 1, "fl": "*"})
    documents = data["response"]["docs"]
    return documents[0] if documents else None


# -- automatic recommendation -------------------------------------------------

MLT = "qf=title,text mintf=1 mindf=2 minwl=4 maxdfpct=30 maxqt=25 boost=true"


def similar(doc_id: str, count: int = 6, exclude: set[str] | None = None,
            exclude_titles: set[str] | None = None, seed: dict | None = None) -> list[dict]:
    """Vehicles similar to one document: content similarity plus shared attributes.

    Content: Solr's MoreLikeThis takes the most characteristic terms of the
    document (highest tf-idf in its title and text) and runs them as a query.
    Attributes: candidates in the same category, with the same transmission,
    make or number of seats get a bonus. Each recommendation carries the
    reasons it was picked, so the interface can explain itself.
    """
    seed = seed or get(doc_id)
    if not seed:
        return []

    clauses = [f'_query_:"{{!mlt {MLT}}}{doc_id}"']
    if seed.get("category"):
        clauses.append(f"category:({' OR '.join(quote(value) for value in seed['category'])})^=6")
    if seed.get("transmission"):
        clauses.append(f"transmission:{quote(seed['transmission'])}^=2")
    if seed.get("make"):
        clauses.append(f"make:{quote(seed['make'])}^=3")
    if seed.get("seats"):
        clauses.append(f"seats:{int(seed['seats'])}^=2")
    data = solr("select", {
        "q": " OR ".join(clauses),
        "defType": "lucene",
        "fq": f"-id:{quote(doc_id)}",
        "fl": RESULT_FIELDS + ",score",
        "rows": count * 5,
    })

    exclude = exclude or set()
    seen_titles = {title.lower() for title in (exclude_titles or set())} | {seed.get("title", "").lower()}
    documents = []
    for doc in data["response"]["docs"]:
        title = doc.get("title", "").lower()
        if doc["id"] in exclude or title in seen_titles:
            continue
        seen_titles.add(title)
        doc["reasons"] = reasons(seed, doc)
        documents.append(doc)
        if len(documents) == count:
            break
    return documents


def reasons(seed: dict, doc: dict) -> list[str]:
    """Why `doc` was recommended for `seed`, in words."""
    found = []
    shared = [category for category in doc.get("category", []) if category in seed.get("category", [])]
    if shared:
        found.append("Same category: " + ", ".join(shared))
    if seed.get("make") and doc.get("make") == seed["make"]:
        found.append(f"Also a {seed['make']}")
    if seed.get("transmission") and doc.get("transmission") == seed["transmission"]:
        found.append(f"{seed['transmission']} too")
    if seed.get("seats") and doc.get("seats") == seed["seats"]:
        found.append(f"Also {seed['seats']} seats")
    return found or ["Similar description"]


def recommend_for_results(documents: list[dict], count: int = 6) -> list[dict]:
    """Recommendations for a result page: vehicles similar to its top results
    that are not already on the page. Each carries the result it is similar to."""
    on_page = {doc["id"] for doc in documents}
    titles = {doc.get("title", "") for doc in documents}
    per_seed = []
    for seed in documents[:3]:
        found = similar(seed["id"], count=count, exclude=on_page, exclude_titles=titles)
        for doc in found:
            doc["because"] = seed
        per_seed.append(found)

    # take turns between the seeds so that each top result contributes
    recommendations: list[dict] = []
    chosen: set[str] = set()
    chosen_titles: set[str] = set()
    for rank in range(count):
        for found in per_seed:
            if rank >= len(found) or len(recommendations) >= count:
                continue
            doc = found[rank]
            if doc["id"] in chosen or doc.get("title", "").lower() in chosen_titles:
                continue
            chosen.add(doc["id"])
            chosen_titles.add(doc.get("title", "").lower())
            recommendations.append(doc)
    return recommendations
