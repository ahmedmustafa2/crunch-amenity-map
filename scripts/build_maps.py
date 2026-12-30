"""Build docs/nyc.html, docs/us.html and docs/index.html from data/crunch_locations.csv.

Also refreshes the club-count table in README.md.
"""
import csv
import math
import re
from collections import Counter
from html import escape
from pathlib import Path

import folium
from branca.element import MacroElement, Template
from folium.elements import JSCSSMixin
from folium.plugins import FeatureGroupSubGroup, MarkerCluster

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "crunch_locations.csv"
DOCS = ROOT / "docs"
README = ROOT / "README.md"

TIERS = {
    1: ("#7C3AED", "Steam room"),
    2: ("#EA580C", "Sauna, no steam room"),
    3: ("#2563EB", "Neither, Signature club"),
    4: ("#6B7280", "Neither, franchise club"),
}
MIDTOWN = (40.7549, -73.9840)
NYC_RADIUS_MILES = 15


def load_clubs():
    with DATA.open(encoding="utf-8", newline="") as f:
        clubs = list(csv.DictReader(f))
    for c in clubs:
        c["lat"], c["lng"], c["tier"] = float(c["lat"]), float(c["lng"]), int(c["tier"])
        for key in ("is_signature", "has_steam", "has_sauna"):
            c[key] = c[key] == "True"
    return clubs


def miles_between(a, b):
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def in_nyc_metro(club):
    return (club["state"] in ("NY", "NJ")
            and miles_between(MIDTOWN, (club["lat"], club["lng"])) <= NYC_RADIUS_MILES)


def amenity_labels(club):
    labels = ["Steam Room"] if club["has_steam"] else []
    if club["has_sauna"]:
        labels += {
            "dry": ["Dry Sauna"],
            "infrared": ["Infrared Sauna"],
            "dry+infrared": ["Dry Sauna", "Infrared Sauna"],
        }.get(club["sauna_type"], ["Sauna"])
    return labels or ["None"]


def popup_html(club):
    color, label = TIERS[club["tier"]]
    address = f"{club['address']}, {club['city']}, {club['state']} {club['zip']}"
    return f"""<div class="club">
<h3>Crunch {escape(club['name'])}</h3>
<span class="badge" style="background:{color}">Tier {club['tier']}: {label}</span>
<p>{escape(address)}</p>
<p><b>Amenities:</b> {', '.join(amenity_labels(club))}<br>
<b>Signature:</b> {'Yes' if club['is_signature'] else 'No (franchise)'}</p>
<a href="{escape(club['url'])}" target="_blank" rel="noopener">View on crunch.com</a>
</div>"""


class PositronBasemap(JSCSSMixin, MacroElement):
    """Positron basemap from OpenFreeMap.

    CARTO's own Positron tiles now return an "API KEY REQUIRED" image without a key.
    """

    default_js = [
        ("maplibre", "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js"),
        ("maplibre-leaflet",
         "https://cdn.jsdelivr.net/npm/@maplibre/maplibre-gl-leaflet@0.0.22/leaflet-maplibre-gl.js"),
    ]
    default_css = [
        ("maplibre-css", "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css"),
    ]
    _template = Template("""
{% macro script(this, kwargs) %}
{{ this._parent.get_name() }}.setMinZoom(3).setMaxZoom(18);
L.maplibreGL({style: 'https://tiles.openfreemap.org/styles/positron'}).addTo({{ this._parent.get_name() }});
{{ this._parent.get_name() }}.attributionControl.addAttribution(
  '<a href="https://openfreemap.org">OpenFreeMap</a> &copy; <a href="https://www.openmaptiles.org/">OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>');
{% endmacro %}
""")

    def __init__(self):
        super().__init__()
        self._name = "PositronBasemap"


class Legend(MacroElement):
    """Legend with per-tier counts. The total follows the layer toggles."""

    _template = Template("""
{% macro header(this, kwargs) %}
<style>
.club{font:14px/1.45 system-ui,sans-serif;min-width:210px}
.club h3{font-size:16px;font-weight:700;margin:0 0 6px}
.club p{margin:8px 0}
.badge{color:#fff;border-radius:4px;padding:2px 8px;font-size:12px;font-weight:600;display:inline-block}
.legend{position:fixed;left:12px;bottom:24px;z-index:1000;background:#fff;color:#111827;
  border-radius:8px;box-shadow:0 1px 6px rgba(0,0,0,.3);padding:10px 14px;font:13px/1.7 system-ui,sans-serif}
.legend .title{font-weight:700}
.legend .row{display:grid;grid-template-columns:12px 1fr auto;gap:8px;align-items:center;margin:0}
.legend .row>*{width:auto;margin:0;padding:0}
.legend .row>.dot{width:12px}
.legend .row.off{opacity:.4}
.dot{width:12px;height:12px;border-radius:50%;display:inline-block}
.legend .n{font-variant-numeric:tabular-nums;font-weight:600;text-align:right}
.cluster{background:#111827;color:#fff;border:2px solid #fff;border-radius:50%;
  box-shadow:0 1px 4px rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;
  font:600 13px system-ui,sans-serif}
@media(max-width:600px){.legend{bottom:52px;font-size:12px;line-height:1.5;padding:8px 10px}}
</style>
{% endmacro %}
{% macro html(this, kwargs) %}
<div class="legend" role="region" aria-label="Map legend">
<div class="title">{{ this.heading }}</div>
{% for t in this.tiers %}<div class="row" data-tier="{{ t.tier }}"><span class="dot" style="background:{{ t.color }}"></span><span>{{ t.label }}</span><span class="n">{{ t.count }}</span></div>
{% endfor %}<div class="shown">Showing <b>{{ this.total }}</b> of {{ this.total }} open clubs</div>
</div>
{% endmacro %}
{% macro script(this, kwargs) %}
(function () {
  var map = {{ this._parent.get_name() }};
  var layers = [{% for t in this.tiers %}{tier: {{ t.tier }}, count: {{ t.count }}, layer: {{ t.layer }}},{% endfor %}];
  function update() {
    var shown = 0;
    layers.forEach(function (l) {
      var on = map.hasLayer(l.layer);
      if (on) shown += l.count;
      document.querySelector('.legend [data-tier="' + l.tier + '"]').classList.toggle('off', !on);
    });
    document.querySelector('.legend .shown b').textContent = shown;
  }
  map.on('overlayadd overlayremove', update);
  if (window.innerWidth < 600) {{ this.control }}.collapse();
})();
{% endmacro %}
""")

    def __init__(self, heading, tiers, control):
        super().__init__()
        self._name = "Legend"
        self.heading, self.tiers, self.control = heading, tiers, control
        self.total = sum(t["count"] for t in tiers)


CLUSTER_ICON = """function (cluster) {
  var n = cluster.getChildCount(), size = n < 10 ? 30 : n < 50 ? 38 : 46;
  return L.divIcon({html: '<div class="cluster" style="width:' + size + 'px;height:' + size + 'px">' + n + '</div>',
                    className: '', iconSize: [size, size]});
}"""


def build_map(clubs, title, center, zoom, clustered):
    fmap = folium.Map(location=center, zoom_start=zoom, tiles=None)
    PositronBasemap().add_to(fmap)
    fmap.get_root().title = title
    parent = None
    if clustered:
        parent = MarkerCluster(control=False, icon_create_function=CLUSTER_ICON,
                               options={"maxClusterRadius": 45}).add_to(fmap)
    counts = Counter(c["tier"] for c in clubs)
    legend_rows = []
    for tier, (color, label) in TIERS.items():
        name = f'<span class="dot" style="background:{color}"></span> {label}'
        group = FeatureGroupSubGroup(parent, name) if clustered else folium.FeatureGroup(name)
        group.add_to(fmap)
        for club in (c for c in clubs if c["tier"] == tier):
            folium.CircleMarker(
                (club["lat"], club["lng"]), radius=8, color="#fff", weight=2,
                fill=True, fill_color=color, fill_opacity=0.95,
                tooltip=escape(club["name"]),
                popup=folium.Popup(popup_html(club), max_width=300),
            ).add_to(group)
        legend_rows.append({"tier": tier, "color": color, "label": label,
                            "count": counts[tier], "layer": group.get_name()})
    control = folium.LayerControl(collapsed=False).add_to(fmap)
    Legend(title, legend_rows, control.get_name()).add_to(fmap)
    return fmap


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Crunch Fitness steam room and sauna map</title>
<meta name="description" content="Interactive maps of which open U.S. Crunch Fitness clubs list a steam room or sauna.">
<style>
*{box-sizing:border-box}
body{margin:0;height:100vh;height:100dvh;display:flex;flex-direction:column;font:15px/1.4 system-ui,sans-serif;color:#111827}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:10px 16px;border-bottom:1px solid #d1d5db}
h1{font-size:16px;margin:0 auto 0 0}
a{color:#111827}
.tab{padding:6px 14px;border:1px solid #6b7280;border-radius:6px;text-decoration:none}
.tab[aria-current]{background:#111827;color:#fff;border-color:#111827}
a:focus-visible{outline:3px solid #2563eb;outline-offset:2px}
@media(max-width:600px){h1{width:100%}}
iframe{flex:1;width:100%;border:0}
</style>
</head>
<body>
<nav>
<h1>Crunch steam rooms and saunas</h1>
<a class="tab" href="nyc.html" target="map" data-map="nyc" aria-current="true">NYC</a>
<a class="tab" href="us.html" target="map" data-map="us">United States</a>
<span>Click or tap a dot for club details.</span>
<span>Full screen: <a href="nyc.html">NYC</a> &middot; <a href="us.html">US</a></span>
</nav>
<iframe name="map" src="nyc.html" title="Interactive club map"></iframe>
<script>
var tabs = document.querySelectorAll('.tab');
tabs.forEach(function (tab) {
  tab.addEventListener('click', function () {
    tabs.forEach(function (t) { t.removeAttribute('aria-current'); });
    tab.setAttribute('aria-current', 'true');
  });
});
</script>
</body>
</html>
"""


def update_readme(nyc, us):
    if not README.exists():
        return
    n, u = Counter(c["tier"] for c in nyc), Counter(c["tier"] for c in us)
    rows = ["| Tier | NYC metro | US |", "|---|---:|---:|"]
    dots = {1: "🟣", 2: "🟠", 3: "🔵", 4: "⚪"}
    rows += [f"| {dots[t]} {label} | {n[t]} | {u[t]} |" for t, (_, label) in TIERS.items()]
    rows.append(f"| **All open clubs** | **{len(nyc)}** | **{len(us)}** |")
    block = "<!-- counts:start -->\n" + "\n".join(rows) + "\n<!-- counts:end -->"
    text = README.read_text(encoding="utf-8")
    README.write_text(re.sub(r"<!-- counts:start -->.*?<!-- counts:end -->", lambda _: block,
                             text, flags=re.S), encoding="utf-8", newline="\n")


def main():
    us = load_clubs()
    nyc = [c for c in us if in_nyc_metro(c)]
    DOCS.mkdir(exist_ok=True)
    build_map(nyc, "Crunch clubs: NYC metro", (40.725, -73.985), 12, False).save(DOCS / "nyc.html")
    build_map(us, "Crunch clubs: United States", (39.8283, -98.5795), 4, True).save(DOCS / "us.html")
    (DOCS / "index.html").write_text(INDEX_HTML, encoding="utf-8", newline="\n")
    (DOCS / ".nojekyll").touch()
    update_readme(nyc, us)
    print(f"Built NYC map ({len(nyc)} clubs) and US map ({len(us)} clubs)")


if __name__ == "__main__":
    main()
