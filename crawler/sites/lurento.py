"""Lurento: one page per luxury / sports car model."""

from __future__ import annotations

from typing import Iterator

from ..fetch import Fetcher
from ..normalize import (clean, document, dominant_category, first_int, infer_categories, meta, soup_of,
                         text_blocks)

NAME = "Lurento"
BASE = "https://lurento.com"
SITEMAP = f"{BASE}/sitemap.xml"


def urls(fetcher: Fetcher) -> list[str]:
    # /vehicle/<model>/ pages only. /inventory/ pages are single cars with
    # live prices, which the collection deliberately leaves out.
    return [url for url in fetcher.sitemap_urls(SITEMAP) if url.startswith(f"{BASE}/vehicle/")]


def parse(url: str, html: str) -> Iterator[dict]:
    soup = soup_of(html)
    sidebar = soup.select_one(".vehicle-sidebar")
    if not sidebar:
        return

    # sidebar list: Model / Manufacturer / Type / Seats / Bags / Top Speed / Horse Powers
    specs: dict[str, str] = {}
    for item in sidebar.select("ul li"):
        key, _, value = clean(item.get_text(" ", strip=True)).partition(":")
        if value.strip():
            specs[key.strip()] = value.strip()

    make, model = specs.get("Manufacturer"), specs.get("Model")
    title = clean(f"{make or ''} {model or ''}")
    if not title:
        return

    description_box = soup.select_one(".desc-box")
    blocks = text_blocks(description_box) if description_box else []
    # the description ends with a row of "Rent <brand> in <country>" links
    blocks = [block for block in blocks if not (block.startswith("Rent ") and " · " in block)]
    text = " ".join(blocks)

    yield document(
        url=url,
        source=NAME,
        doc_type="model",
        title=title,
        make=make,
        model=model,
        category=infer_categories(specs.get("Type", "")) or dominant_category(text),
        seats=first_int(specs.get("Seats")),
        bags=first_int(specs.get("Bags")),
        specs=[f"{key}: {value}" for key, value in specs.items()],
        description=meta(soup, "description"),
        text=text,
        image=meta(soup, "og:image"),
    )
