"""Check the dataset and the built maps. Exits non-zero on any failure."""
import csv
import sys
from collections import Counter
from html.parser import HTMLParser

from build_maps import DATA, DOCS

# (lat min, lat max, lng min, lng max)
US_BOUNDS = {"AK": (51, 72, -180, -129), "HI": (18.5, 22.5, -161, -154), "PR": (17.8, 18.6, -67.4, -65.1)}
MAINLAND = (24.4, 49.4, -125, -66.9)
SPOT_CHECK = ["E 34th St", "E 59th St", "Tribeca", "Ft Greene", "Park Slope"]
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
failures = []


def check(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}{': ' + str(detail) if detail != '' else ''}")
    if not ok:
        failures.append(label)


class Balance(HTMLParser):
    """Flags unclosed or mismatched tags."""

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.seen = [], [], set()

    def handle_starttag(self, tag, attrs):
        self.seen.add(tag)
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.seen.add(tag)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.errors.append(f"</{tag}> at line {self.getpos()[0]}")


def in_bounds(row):
    south, north, west, east = US_BOUNDS.get(row["state"], MAINLAND)
    return south <= float(row["lat"]) <= north and west <= float(row["lng"]) <= east


def expected_tier(r):
    if r["has_steam"] == "True":
        return "1"
    if r["has_sauna"] == "True":
        return "2"
    return "3" if r["is_signature"] == "True" else "4"


def main():
    with DATA.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    # Manhattan zips start 100-102, Brooklyn 112.
    city = [r for r in rows if r["state"] == "NY" and r["zip"][:3] in ("100", "101", "102", "112")]
    check("Open US clubs > 500", len(rows) > 500, len(rows))
    check("Manhattan + Brooklyn clubs >= 20", len(city) >= 20, len(city))
    check("No null tier", all(r["tier"] in "1234" and r["tier"] for r in rows))
    check("No null coordinates", all(r["lat"] and r["lng"] for r in rows))
    outside = [r["name"] for r in rows if not in_bounds(r)]
    check("All coordinates inside US bounds", not outside, outside or "")
    check("Tier matches amenities", all(r["tier"] == expected_tier(r) for r in rows))
    check("Every steam/sauna claim has matched_text",
          all(bool(r["matched_text"]) == (r["tier"] in "12") for r in rows))
    check("Club ids are unique", len({r["club_id"] for r in rows}) == len(rows))

    for name in ("index.html", "nyc.html", "us.html"):
        path = DOCS / name
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        parser = Balance()
        parser.feed(text)
        ok = (text.lower().startswith("<!doctype html>") and {"html", "head", "body"} <= parser.seen
              and not parser.errors and not parser.stack)
        check(f"docs/{name} is valid HTML", ok, (parser.errors + parser.stack)[:3] or f"{len(text):,} chars")
        if name == "us.html":
            check("US map has every club", text.count("L.circleMarker(") == len(rows),
                  text.count("L.circleMarker("))

    print("\nTiers:", dict(sorted(Counter(r["tier"] for r in rows).items())))
    print("\nname | is_signature | has_steam | has_sauna | tier | matched_text")
    by_name = {r["name"]: r for r in city}
    for name in SPOT_CHECK:
        r = by_name.get(name)
        if r is None:
            check(f"Spot-check club {name}", False, "missing")
            continue
        print(" | ".join(r[k] for k in
                         ("name", "is_signature", "has_steam", "has_sauna", "tier", "matched_text")))
    if failures:
        sys.exit(f"\n{len(failures)} check(s) failed")
    print("\nAll checks passed")


if __name__ == "__main__":
    main()
