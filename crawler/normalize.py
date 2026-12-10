"""Helpers that turn site-specific values into the shared document schema."""

from __future__ import annotations

import hashlib
import re

from bs4 import BeautifulSoup, Tag

# Vehicle categories used for filtering. A vehicle can belong to several.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "SUV & 4x4": ("suv", "suvs", "crossover", "4x4", "4wd", "four wheel drive", "4 wheel drive", "all terrain", "off road"),
    "Sedan": ("sedan", "sedans", "saloon", "limousine"),
    "Economy & Compact": ("economy", "compact", "mini", "hatchback", "city car", "small car", "subcompact"),
    "Van & Minivan": ("van", "vans", "minivan", "minivans", "minibus", "people carrier", "passenger van", "sprinter",
                      "mpv"),
    "Convertible": ("convertible", "convertibles", "cabrio", "cabriolet", "roadster", "spyder", "spider", "open top"),
    "Sports Car": ("sports car", "sports cars", "sport car", "supercar", "supercars", "coupe", "muscle car", "fun cars"),
    "Luxury": ("luxury", "prestige", "executive", "dream"),
    "Station Wagon": ("wagon", "station wagon", "estate", "touring"),
    "Pickup & Truck": ("pickup", "pick up", "truck", "trucks"),
    "Electric & Hybrid": ("electric", "ev", "evs", "hybrid", "plug in", "tesla"),
}


def clean(text: str | None) -> str:
    """Collapse whitespace."""
    return re.sub(r"\s+", " ", text or "").strip()


def make_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def first_int(text: str | None) -> int | None:
    match = re.search(r"\d+", text or "")
    return int(match.group()) if match else None


# Size classes that mean "ordinary car" unless a body type says otherwise
# ("full-size SUV" is an SUV, "full-size car" is a sedan).
SEDAN_SIZE_WORDS = ("fullsize", "full size", "midsize", "mid size", "intermediate", "standard car")
OTHER_BODY_TYPES = ("SUV & 4x4", "Van & Minivan", "Pickup & Truck", "Convertible", "Station Wagon", "Sports Car")


def _words(*texts: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", " ".join(texts).lower()) + " "


def infer_categories(*texts: str) -> list[str]:
    """Categories whose keywords occur (as whole words) in the given texts."""
    haystack = _words(*texts)
    found = [
        category
        for category, keywords in CATEGORY_KEYWORDS.items()
        if any(f" {keyword} " in haystack for keyword in keywords)
    ]
    if ("Sedan" not in found and not any(body in found for body in OTHER_BODY_TYPES)
            and any(f" {word} " in haystack for word in SEDAN_SIZE_WORDS)):
        found.append("Sedan")
    return found


def dominant_category(text: str) -> list[str]:
    """Fallback for pages whose title names no category: the one category
    whose keywords are used most in the running text (at least twice)."""
    haystack = _words(text)
    counts = {category: sum(haystack.count(f" {keyword} ") for keyword in keywords)
              for category, keywords in CATEGORY_KEYWORDS.items()}
    best = max(counts, key=counts.get)
    return [best] if counts[best] >= 2 else []


def normalize_transmission(text: str | None) -> str | None:
    value = (text or "").lower()
    if "auto" in value:
        return "Automatic"
    if "manual" in value:
        return "Manual"
    return None


def normalize_fuel(text: str | None) -> str | None:
    value = (text or "").lower()
    for needle, fuel in (("hybrid", "Hybrid"), ("electric", "Electric"), ("diesel", "Diesel"),
                         ("petrol", "Petrol"), ("gasoline", "Petrol"), ("gas", "Petrol")):
        if needle in value:
            return fuel
    return None


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def meta(soup: BeautifulSoup, name: str) -> str:
    tag = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
    return clean(tag.get("content")) if tag else ""


BOILERPLATE_TAGS = ("script", "style", "noscript", "svg", "nav", "header", "footer", "form", "select", "button",
                    "iframe", "table")


def text_blocks(root: Tag, tags: tuple[str, ...] = ("h2", "h3", "h4", "p", "li")) -> list[str]:
    """Text of the content elements below `root`, in page order.

    Navigation, forms and other repeated page furniture are skipped, as are
    blocks that repeat an earlier one.
    """
    blocks: list[str] = []
    seen: set[str] = set()
    for element in root.find_all(tags):
        if element.find_parent(BOILERPLATE_TAGS):
            continue
        if element.name == "li" and element.find(("p", "li")):
            continue  # its children are collected on their own
        text = clean(element.get_text(" ", strip=True))
        link = element.find("a")
        if link and len(text) < 60 and clean(link.get_text(" ", strip=True)) == text:
            continue  # a bare link: menus, country lists, "see also" rows
        # some pages render the same sentence twice inside one block
        half = len(text) // 2
        if half > 20 and text[:half].strip() == text[half:].strip():
            text = text[:half].strip()
        if len(text) < 3 or text.lower() in seen:
            continue
        seen.add(text.lower())
        if element.name.startswith("h") and text[-1] not in ".:?!":
            text += "."
        blocks.append(text)
    return blocks


def document(**fields) -> dict:
    """Build one collection document, dropping empty values."""
    doc = {key: value for key, value in fields.items() if value not in (None, "", [], {})}
    doc.setdefault("id", make_id(doc["source"], doc["url"], doc.get("title", "")))
    return doc
