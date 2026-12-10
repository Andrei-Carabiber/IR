"""Hertz: the vehicle guide, which lists the fleet per country and category.

hertz.com answers automated clients with a bot challenge, so the English
guide on hertz.ie is used instead; it serves the fleet of every country.
A guide page lists many vehicles, and each listed vehicle becomes a document.
"""

from __future__ import annotations

import re
from typing import Iterator
from urllib.parse import parse_qs, quote, urlsplit

from ..fetch import Fetcher
from ..normalize import (OTHER_BODY_TYPES, clean, document, first_int, infer_categories, make_id, normalize_fuel,
                         normalize_transmission, soup_of)

NAME = "Hertz"
GUIDE = "https://www.hertz.ie/rentacar/vehicleguide/index.jsp?targetPage=vehicleGuideHomeView.jsp"

COUNTRIES = {
    "IE": "Ireland", "GB": "United Kingdom", "IT": "Italy", "CH": "Switzerland", "DE": "Germany",
    "FR": "France", "ES": "Spain", "PT": "Portugal", "NL": "Netherlands", "BE": "Belgium",
    "AT": "Austria", "GR": "Greece", "US": "United States", "CA": "Canada", "AU": "Australia",
    "NZ": "New Zealand",
}

# ACRISS / SIPP code, the four-letter vehicle class used by rental companies
SIPP_SIZE = {"M": "Mini", "N": "Mini", "E": "Economy", "H": "Economy", "C": "Compact", "D": "Compact",
             "I": "Intermediate", "J": "Intermediate", "S": "Standard", "R": "Standard", "F": "Fullsize",
             "G": "Fullsize", "P": "Premium", "U": "Premium", "L": "Luxury", "W": "Luxury", "O": "Oversize",
             "X": "Special"}
SIPP_BODY = {"W": "Station Wagon", "V": "Van & Minivan", "K": "Van & Minivan", "S": "Sports Car",
             "T": "Convertible", "F": "SUV & 4x4", "J": "SUV & 4x4", "G": "SUV & 4x4", "P": "Pickup & Truck",
             "Q": "Pickup & Truck", "N": "Convertible", "L": "Sedan"}
SIPP_TRANSMISSION = {"M": "Manual", "N": "Manual", "C": "Manual", "A": "Automatic", "B": "Automatic",
                     "D": "Automatic"}
SIPP_FUEL = {"D": "Diesel", "Q": "Diesel", "H": "Hybrid", "I": "Hybrid", "E": "Electric", "C": "Electric",
             "V": "Petrol", "Z": "Petrol"}
SIZE_CATEGORY = {"Mini": "Economy & Compact", "Economy": "Economy & Compact", "Compact": "Economy & Compact",
                 "Intermediate": "Sedan", "Standard": "Sedan", "Fullsize": "Sedan", "Premium": "Luxury",
                 "Luxury": "Luxury"}


def country_url(code: str) -> str:
    return f"{GUIDE}&countryCode={code}"


def urls(fetcher: Fetcher) -> list[str]:
    """Category pages of every country, found through the country's guide page."""
    found: list[str] = []
    for code in COUNTRIES:
        html = fetcher.get(country_url(code))
        if not html:
            continue
        categories = re.findall(rf'countryCode={code}&(?:amp;)?category=([^"\'<>]+)["\']', html)
        for category in dict.fromkeys(clean(name) for name in categories):
            if ".jsp" in category:
                continue
            found.append(f"{country_url(code)}&category={quote(category, safe='')}")
    return found


def pretty_name(raw: str) -> str:
    """'(A0) TOYOTA AYGO X' -> 'Toyota Aygo X'"""
    name = re.sub(r"^\([^)]*\)\s*", "", raw)
    name = re.sub(r"\s+-\s+[\w ]*collection\s*$", "", name, flags=re.I)
    words = [word if (len(word) <= 3 and not word.isalpha()) or word in ("BMW", "GMC", "VW", "MG", "DS", "SUV", "EV")
             else word.capitalize() for word in name.split()]
    return " ".join(words)


def parse(url: str, html: str) -> Iterator[dict]:
    query = parse_qs(urlsplit(url).query)
    code = query.get("countryCode", [""])[0]
    guide_category = query.get("category", [""])[0]
    country = COUNTRIES.get(code, code)
    soup = soup_of(html)

    for vehicle in soup.select(".vgVehicle"):
        def part(selector: str) -> str:
            tag = vehicle.select_one(selector)
            return clean(tag.get_text(" ", strip=True)) if tag else ""

        name_tag = vehicle.select_one(".vgVehicleNameOnly")
        if not name_tag:
            continue
        similar = name_tag.select_one(".vgOrSimilar")
        if similar:
            similar.extract()
        raw_name = clean(name_tag.get_text(" ", strip=True))
        name = pretty_name(raw_name)
        if not name:
            continue

        sipp = part(".vgVehicleSipp").upper()
        sipp_text = part(".vgSippDescription")  # "Mini, 2-3 Door, Manual, No Aircon"
        features = [clean(item.get_text(" ", strip=True)) for item in vehicle.select(".vgCarFeatures li")]
        features = [item for item in features if item]

        def feature(word: str) -> str | None:
            return next((item for item in features if word in item.lower()), None)

        # body type from the class description and code; the size class only
        # decides for ordinary cars ("Economy" van is a van, not an economy car)
        size = SIPP_SIZE.get(sipp[0:1])
        body_text = sipp_text.partition(",")[2]
        categories = [category for category in infer_categories(body_text)
                      if category not in ("Luxury", "Electric & Hybrid")]
        categories += [category for category in infer_categories(name)  # "Mini Cooper Cabrio"
                       if category in OTHER_BODY_TYPES and category not in categories]
        body = SIPP_BODY.get(sipp[1:2])
        if body and body not in categories:
            categories.append(body)
        if not categories and SIZE_CATEGORY.get(size or "") in ("Economy & Compact", "Sedan"):
            categories.append(SIZE_CATEGORY[size])
        if size in ("Premium", "Luxury") or infer_categories(guide_category) == ["Luxury"]:
            categories.append("Luxury")
        if not categories:
            categories = infer_categories(guide_category, sipp_text, name)
        transmission = (normalize_transmission(feature("transmission") or sipp_text)
                        or SIPP_TRANSMISSION.get(sipp[2:3]))
        fuel = SIPP_FUEL.get(sipp[3:4]) or normalize_fuel(sipp_text + " " + guide_category)
        if fuel in ("Electric", "Hybrid") and "Electric & Hybrid" not in categories:
            categories.append("Electric & Hybrid")

        make, _, model = name.partition(" ")
        specs = [item for item in [sipp_text, *features, f"Vehicle class code: {sipp}" if sipp else ""] if item]
        sentences = [
            f"{name} or similar",
            f"{size} class vehicle" if size else "",
            sipp_text,
            *features,
            f"Hertz {guide_category} fleet",
        ]
        image = part(".vgPopupImagePath")
        yield document(
            id=make_id(NAME, sipp, name.lower()),
            url=url,
            source=NAME,
            doc_type="model",
            title=f"{name} or similar",
            make=make,
            model=model or None,
            category=categories,
            transmission=transmission,
            fuel=fuel,
            seats=first_int(feature("passenger")),
            doors=first_int(re.search(r"[\d-]+\s*Door", sipp_text).group().split("-")[-1])
            if re.search(r"[\d-]+\s*Door", sipp_text) else None,
            bags=sum(int(n) for n in re.findall(r"\d+", feature("suitcase") or "")) or None,
            country=[country],
            specs=specs,
            description=f"{name} or similar, {sipp_text}" if sipp_text else f"{name} or similar",
            text=". ".join(sentence for sentence in sentences if sentence) + ".",
            image=image if image.startswith("http") else None,
        )


def postprocess(documents: list[dict]) -> list[dict]:
    """Hertz rents the same vehicle class in many countries. The guide entries
    of one vehicle (same name and class code) are merged into a single
    document that lists every country it is offered in."""
    merged: dict[str, dict] = {}
    for doc in documents:
        kept = merged.setdefault(doc["id"], doc)
        for country in doc["country"]:
            if country not in kept["country"]:
                kept["country"].append(country)
    for doc in merged.values():
        doc["text"] += " Available in " + ", ".join(doc["country"]) + "."
    return list(merged.values())
