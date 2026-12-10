"""Car Rental Search web interface.

    python -m webapp.app        # http://localhost:5000
"""

from __future__ import annotations

import time
from urllib.parse import unquote, urlencode, urlsplit

from flask import Flask, abort, render_template, request

from . import search as engine

app = Flask(__name__)

EXAMPLE_QUERIES = ["family SUV with luggage space", "7 seater automatic", "convertible for two",
                   "cheap small car", "electric car long range", "Ferrari"]


def positive_int(name: str) -> int | None:
    value = request.args.get(name, "")
    return int(value) if value.isdigit() and int(value) > 0 else None


@app.template_filter("breadcrumb")
def breadcrumb(url: str) -> str:
    """'https://www.sixt.com/fleet/bmw-rental/x5/' -> 'sixt.com › fleet › bmw-rental › x5'"""
    parts = urlsplit(url)
    host = parts.netloc.removeprefix("www.")
    segments = [unquote(segment) for segment in parts.path.split("/") if segment and "." not in segment]
    return " › ".join([host, *segments[:3]])


@app.context_processor
def helpers():
    def url_with(**changes) -> str:
        """The current search URL with some parameters changed (None removes one)."""
        args = request.args.to_dict(flat=False)
        for key, value in changes.items():
            if value is None:
                args.pop(key, None)
            else:
                args[key] = [value] if not isinstance(value, list) else value
        if "page" not in changes:
            args.pop("page", None)
        return "?" + urlencode(args, doseq=True)

    def without_filter(name: str, value: str) -> str:
        remaining = [item for item in request.args.getlist(name) if item != value]
        return url_with(**{name: remaining or None})

    return {"url_with": url_with, "without_filter": without_filter,
            "facet_labels": engine.FACET_VALUE_LABELS, "sorts": engine.SORTS}


@app.route("/")
def index():
    query = request.args.get("q", "").strip()
    mode = request.args.get("in", "all")
    sort = request.args.get("sort", "relevance")
    page = positive_int("page") or 1
    filters = {name: request.args.getlist(name) for name, _ in engine.FACETS if request.args.getlist(name)}
    min_seats, min_bags = positive_int("seats"), positive_int("bags")
    browse = bool(request.args.get("browse"))
    # nothing asked yet: show the landing page instead of a result list
    home = not (query or filters or min_seats or min_bags or browse)

    context = dict(query=query, mode=mode, sort=sort, page=page, filters=filters, min_seats=min_seats,
                   min_bags=min_bags, facet_definitions=engine.FACETS, examples=EXAMPLE_QUERIES,
                   page_size=engine.PAGE_SIZE, error=None, result=engine.SearchResult(), recommendations=[],
                   browse=browse, seconds=0.0)
    started = time.perf_counter()
    try:
        result = engine.search(query, mode=mode, filters=filters, min_seats=min_seats, min_bags=min_bags,
                               sort=sort, page=page)
        context["result"] = result
        context["seconds"] = time.perf_counter() - started
        if query and result.documents and page == 1:
            context["recommendations"] = engine.recommend_for_results(result.documents)
    except engine.SolrError as error:
        context["error"] = str(error)

    if home:
        return render_template("home.html", **context)
    context["pages"] = max(1, -(-context["result"].total // engine.PAGE_SIZE))
    context["active_filters"] = [(name, value) for name, values in filters.items() for value in values]
    return render_template("index.html", **context)


@app.route("/vehicle/<doc_id>")
def vehicle(doc_id: str):
    try:
        doc = engine.get(doc_id)
        if not doc:
            abort(404)
        recommendations = engine.similar(doc_id, count=8, seed=doc)
    except engine.SolrError as error:
        return render_template("index.html", error=str(error), query="", mode="all", sort="relevance", page=1,
                               pages=1, filters={}, min_seats=None, min_bags=None, active_filters=[],
                               facet_definitions=engine.FACETS, examples=EXAMPLE_QUERIES,
                               page_size=engine.PAGE_SIZE, result=engine.SearchResult(), recommendations=[],
                               browse=False, seconds=0.0), 503
    return render_template("vehicle.html", doc=doc, recommendations=recommendations)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
