# Crunch Fitness steam room and sauna map

### [NYC Map](https://ahmedmustafa2.github.io/crunch-amenity-map/nyc.html) | [US Map](https://ahmedmustafa2.github.io/crunch-amenity-map/us.html)

Which Crunch gyms have a steam room or sauna? These two interactive maps show every open U.S. club, colored by what its own page on crunch.com lists. Nothing to install: open a map, then click or tap a dot for that club's details.

<!-- counts:start -->
| Tier | NYC metro | US |
|---|---:|---:|
| 🟣 Steam room | 4 | 19 |
| 🟠 Sauna, no steam room | 10 | 406 |
| 🔵 Neither, Signature club | 5 | 9 |
| ⚪ Neither, franchise club | 10 | 134 |
| **All open clubs** | **29** | **568** |
<!-- counts:end -->

Data collected December 29, 2026. NYC metro means New York and New Jersey clubs within 15 miles of Midtown. "Signature" clubs are the ones Crunch runs itself; the rest are franchises.

## How it works

- **Collect:** `fetch_crunch.py` reads Crunch's public club list and each club's page, then saves one row per open club to [`data/crunch_locations.csv`](data/crunch_locations.csv).
- **Classify:** each club gets one tier from its amenity list, membership plans and FAQ answers. The `matched_text` column keeps the exact wording behind every steam or sauna claim.
- **Map and check:** `build_maps.py` draws the maps, and `verify.py` tests the counts, coordinates, tiers and HTML.

## Refresh the data

```bash
pip install -r requirements.txt
python scripts/fetch_crunch.py --refresh
python scripts/build_maps.py
python scripts/verify.py
```

Without `--refresh`, the scraper reuses the pages saved in `.cache/`.

## Data notes

- The maps show what Crunch publishes, which may not match what is working in the club today.
- Popups say "Dry Sauna" or "Infrared Sauna" only when Crunch does. Otherwise they say "Sauna", and the CSV records the type as `unspecified`.
- Coming-soon clubs and clubs that have announced a closing date are left out.
- Checked against [ScrapeTable's Crunch list](https://www.scrapetable.com/locations/crunch-fitness) (December 8, 2026): all 565 clubs outside Puerto Rico appear there with the same state and ZIP code.
- Puerto Rico is included. Crunch "Select" clubs count as franchises.
- The basemap is the Positron style from OpenFreeMap, because CARTO's hosted version now needs an API key.

This is an independent project, not affiliated with Crunch Fitness.
