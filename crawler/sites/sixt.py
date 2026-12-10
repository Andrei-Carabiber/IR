"""SIXT: fleet pages (brands, models, seat counts) and vehicle category pages."""

from __future__ import annotations

import re
from typing import Iterator

from ..fetch import Fetcher
from ..normalize import (clean, document, dominant_category, first_int, infer_categories, meta, normalize_fuel,
                         normalize_transmission, soup_of, text_blocks)

NAME = "SIXT"
BASE = "https://www.sixt.com"
FLEET_SITEMAP = f"{BASE}/fleet/sitemap.xml"

# Landing pages of the vehicle categories. Their location sub-pages
# (/suv-rental/italy/rome/ ...) repeat the same text and are left out.
CATEGORY_PAGES = [
    "suv-rental", "luxury-cars", "convertible-rental", "minivan-rental", "sports-car-rental",
    "station-wagon-rental", "electric-car-rental", "economy-car-rental", "compact-car-rental",
    "automatic-car-rental", "pickup-truck-rental", "truck-rental",
]

BRAND_NAMES = {"bmw": "BMW", "gmc": "GMC", "vw-volkswagen": "Volkswagen", "mercedes-benz": "Mercedes-Benz",
               "land-rover": "Land Rover", "rolls-royce": "Rolls-Royce", "mini": "MINI"}

# Text after these headings is site furniture, not vehicle content.
STOP_HEADINGS = ("more.", "help and support.", "inspiration.", "our products.", "settings and legal.")


def urls(fetcher: Fetcher) -> list[str]:
    fleet = [url for url in fetcher.sitemap_urls(FLEET_SITEMAP) if "/fleet/" in url]
    return fleet + [f"{BASE}/{slug}/" for slug in CATEGORY_PAGES]


def vehicle_image(soup) -> str | None:
    """The cut-out vehicle picture (a PNG); the og:image is the same on every page."""
    for image in soup.find_all("img", src=True):
        if "img.sixt.com" in image["src"] and image["src"].endswith(".png"):
            return re.sub(r"img\.sixt\.com/\d+/", "img.sixt.com/400/", image["src"])  # 400 px wide rendition
    return None


def parse(url: str, html: str) -> Iterator[dict]:
    soup = soup_of(html)
    heading = soup.find("h1")
    if not heading:
        return
    title = clean(heading.get_text(" ", strip=True))

    # two-column table: Seats / Doors / Gearshift / Fuel type / Bags
    specs: dict[str, str] = {}
    for row in soup.select("table tr"):
        cells = [clean(cell.get_text(" ", strip=True)) for cell in row.find_all("td")]
        if len(cells) == 2 and cells[0] and cells[1]:
            specs.setdefault(cells[0], cells[1])

    blocks = [block for block in text_blocks(soup.body) if block.lower() not in STOP_HEADINGS]
    # drop the booking widget labels that precede the first real paragraph
    while blocks and len(blocks[0]) < 40 and not blocks[0].endswith("."):
        blocks.pop(0)
    text = " ".join(blocks)

    path = [part for part in url.replace(BASE, "").split("/") if part]
    make = model = None
    is_model = len(path) == 3 and path[0] == "fleet" and path[1].endswith("-rental")
    if len(path) >= 2 and path[0] == "fleet" and "-rental" in path[1] and "car-rental" not in path[1]:
        slug = path[1].split("-rental")[0]
        make = BRAND_NAMES.get(slug, slug.replace("-", " ").title())
    if is_model:
        model = re.sub(r"\b(car rental|rental|with sixt|sixt rent a car)\b", "", title, flags=re.I)
        model = clean(re.sub(re.escape(make or "") + r"|\bVW\b|\bMercedes\b", "", model, flags=re.I)) or None

    description = meta(soup, "description")
    yield document(
        url=url,
        source=NAME,
        doc_type="model" if is_model else "category",
        title=title,
        make=make,
        model=model,
        category=infer_categories(title, description, " ".join(path)) or dominant_category(text),
        transmission=normalize_transmission(specs.get("Gearshift")),
        fuel=normalize_fuel(specs.get("Fuel type")),
        seats=first_int(specs.get("Seats")) or (first_int(path[1]) if "seater" in url else None),
        doors=first_int(specs.get("Doors")),
        bags=first_int(specs.get("Bags")),
        specs=[f"{key}: {value}" for key, value in specs.items()],
        description=description,
        text=text,
        image=vehicle_image(soup),
    )
