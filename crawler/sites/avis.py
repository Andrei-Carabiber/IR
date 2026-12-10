"""Avis: car model pages, brand pages and car group (size class) pages."""

from __future__ import annotations

import re
from typing import Iterator

from ..fetch import Fetcher
from ..normalize import (clean, document, dominant_category, first_int, infer_categories, meta, normalize_fuel,
                         normalize_transmission, soup_of, text_blocks)

NAME = "Avis"
BASE = "https://www.avis.com"
SITEMAP = f"{BASE}/en/sitemap.xml"
SKIP = ("/ev-locations",)

BRANDS = {"cadillac", "chevrolet", "dodge", "ford", "gmc", "honda", "hyundai", "jeep", "kia", "lincoln",
          "mazda", "nissan", "toyota"}


def urls(fetcher: Fetcher) -> list[str]:
    return [url for url in fetcher.sitemap_urls(SITEMAP)
            if "/en/cars/" in url and not url.endswith(SKIP)]


def parse(url: str, html: str) -> Iterator[dict]:
    soup = soup_of(html)
    main = soup.find("main")
    heading = main.find("h1") if main else None
    if not heading:
        return
    title = clean(heading.get_text(" ", strip=True))

    # feature icons: "4 Doors", "5 Seats", "A/C", "Automatic", "1 Large Bag"
    features = [clean(tag.get_text(" ", strip=True))
                for tag in main.select('[data-testid="vehicle-features-item-heading"]')]
    features = list(dict.fromkeys(feature for feature in features if feature))

    # first photo of a car; the og:image is the same Avis banner on every page
    image = next((tag["src"] for tag in main.find_all("img", src=True)
                  if "/content/dam/cars/" in tag["src"] or re.search(r"abggwebprod/(19|20)\d\d-", tag["src"])), None)

    for selector in ('[data-testid="booking-widget-sticky-wrapper"]', '[data-testid="header-component"]',
                     '[data-testid="breadcrumbs-wrapper"]', '[data-testid="header-seo-navigation"]',
                     '[data-testid="vehicle-features-component"]'):
        for tag in main.select(selector):
            tag.decompose()
    text = " ".join(text_blocks(main))

    path = [part for part in url.replace(BASE, "").split("/") if part][2:]  # after /en/cars
    make = model = None
    if path and path[0] in BRANDS:
        make = "GMC" if path[0] == "gmc" else path[0].title()
        if len(path) == 2:
            model = re.sub(r"\bRental\b", "", title).replace(make, "").strip() or None

    def feature(word: str) -> str | None:
        return next((item for item in features if word in item.lower()), None)

    bags = [first_int(item) or 0 for item in features if "bag" in item.lower()]
    page_title = clean(soup.title.string) if soup.title and soup.title.string else ""
    description = meta(soup, "description")
    yield document(
        url=url,
        source=NAME,
        doc_type="model" if model else "category",
        title=title,
        make=make,
        model=model,
        category=(infer_categories(title, page_title, " ".join(path)) or infer_categories(description)
                  or dominant_category(text)),
        transmission=normalize_transmission(feature("automatic") or feature("manual")),
        fuel=normalize_fuel(feature("electric") or feature("hybrid")),
        seats=first_int(feature("seat")),
        doors=first_int(feature("door")),
        bags=sum(bags) or None,
        specs=features,
        description=description,
        text=text,
        image=image,
    )
