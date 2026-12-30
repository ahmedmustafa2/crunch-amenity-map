"""Scrape open U.S. Crunch Fitness clubs into data/crunch_locations.csv.

Usage: python scripts/fetch_crunch.py [--refresh]
Responses are cached in .cache/, so re-runs are offline unless --refresh is passed.
"""
import argparse
import csv
import html
import json
import re
import time
from collections import Counter

from crunch_client import ROOT, club_details, club_index, club_url, get_cached

OUT = ROOT / "data" / "crunch_locations.csv"
COLUMNS = ["club_id", "name", "address", "city", "state", "zip", "lat", "lng", "is_signature",
           "has_steam", "has_sauna", "sauna_type", "tier", "matched_text", "url"]

OPEN_CODES = {2, 4}  # open, open_(no_online_sales). 1, 3 and 7 are coming soon.
CLOSING = re.compile(r"will close on \w+, \w+ \d+, \d{4}", re.I)

STEAM = re.compile(r"\bsteam\s*rooms?\b", re.I)
SAUNA = re.compile(r"\bsaunas?\b", re.I)
INFRARED = re.compile(r"\b(infrared|infrafred|infared|redzone)\s+saunas?", re.I)
DRY = re.compile(r"\bdry\s+(rock\s+)?saunas?", re.I)
# Crunch gives this the same description as its "Red Light Therapy" booths: light, not heat.
NOT_A_SAUNA = {"Red Light Therapy Sauna"}


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def snippet(text, match, width=60):
    start, end = max(0, match.start() - width), min(len(text), match.end() + width)
    return ("..." if start else "") + text[start:end].strip() + ("..." if end < len(text) else "")


def evidence(club):
    """Yield (source, text) for club-specific claims only.

    Photo captions, amenity descriptions and page chrome are left out: they carry
    boilerplate such as "saunas, steam rooms, and more" at clubs that have neither.
    FAQ questions are left out too, since only the answer is a claim.
    """
    names = [("amenity", a["name"]) for a in club["amenities"]]
    for plan in club["plans"]:
        for key, items in plan.items():
            if key.startswith("amenities"):
                names += [("plan", a["name"]) for a in items]
    yield from (n for n in dict.fromkeys(names) if n[1] not in NOT_A_SAUNA)
    for faq in club["faqs"]:
        yield "FAQ", clean(faq["description"])


def classify(club, is_signature):
    facts = list(evidence(club))

    def first(pattern):
        for source, text in facts:
            if match := pattern.search(text):
                return f"{source}: {snippet(text, match)}"
        return None

    steam, sauna = first(STEAM), first(SAUNA)
    infrared, dry = first(INFRARED), first(DRY)
    types = []
    if dry:
        types.append("dry")
    if infrared:
        types.append("infrared")
    # "Sauna" and "Infrared Sauna" are separate entries in Crunch's amenity list.
    plain = next((f"{source}: Sauna" for source, text in facts
                  if source != "FAQ" and text == "Sauna"), None)
    if sauna and not dry and (plain or not infrared):
        types.append("unspecified")
    tier = 1 if steam else 2 if sauna else 3 if is_signature else 4
    matched = dict.fromkeys(m for m in (steam, sauna, plain, dry, infrared) if m)
    return {"has_steam": bool(steam), "has_sauna": bool(sauna), "sauna_type": "+".join(types),
            "tier": tier, "matched_text": "; ".join(matched)}


def geocode(address):
    """Fallback for clubs without coordinates. Nominatim allows 1 request per second."""
    query = re.sub(r"[^\w]+", "+", address)
    name = f"geocode/{query}.json"
    time.sleep(1)
    hits = json.loads(get_cached(
        f"https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=us&q={query}",
        name))
    if not hits:
        raise RuntimeError(f"Could not geocode {address}")
    print(f"Geocoded {address} -> {hits[0]['lat']}, {hits[0]['lon']}")
    return float(hits[0]["lat"]), float(hits[0]["lon"])


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--refresh", action="store_true", help="ignore the cache and re-fetch")
    refresh = args.parse_args().refresh

    us = [c for c in club_index(refresh) if c["address"]["country_code"] == "US"]
    is_open = [c for c in us if c["status_code"] in OPEN_CODES]
    print(f"{len(us)} U.S. clubs listed, {len(us) - len(is_open)} coming soon (skipped)")
    details = club_details([c["slug"] for c in is_open], refresh)

    rows, geocoded = [], 0
    for c in is_open:
        detail, addr = details[c["slug"]], c["address"]
        if closing := CLOSING.search(detail["page_text"]):
            print(f"Skipped {c['name']}, {addr['state']}: page says it {closing[0]}")
            continue
        street = clean(", ".join(p for p in (addr["address_1"], addr["address_2"]) if p))
        lat, lng = c["latitude"], c["longitude"]
        if not lat or not lng:
            lat, lng = geocode(f"{addr['address_1']}, {addr['city']}, {addr['state']} {addr['zip']}")
            geocoded += 1
        is_signature = c["club_type"] == "signature_club"
        rows.append({
            "club_id": c["id"], "name": clean(c["name"]), "address": street,
            "city": clean(addr["city"]), "state": addr["state"], "zip": addr["zip"],
            "lat": lat, "lng": lng, "is_signature": is_signature,
            **classify(detail, is_signature), "url": club_url(c["slug"]),
        })
    rows.sort(key=lambda r: (r["state"], r["city"], r["name"]))
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} open clubs ({geocoded} geocoded) to {OUT.relative_to(ROOT)}")
    print("Tiers:", dict(sorted(Counter(r["tier"] for r in rows).items())))


if __name__ == "__main__":
    main()
