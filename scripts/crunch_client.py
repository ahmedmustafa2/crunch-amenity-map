"""Cached, polite HTTP access to crunch.com's public club data."""
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
BASE = "https://www.crunch.com"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; club-amenity-research/1.0)"}
WORKERS = 6
MAX_TRIES = 5

_local = threading.local()


def _session():
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers.update(HEADERS)
    return _local.session


def get_cached(url, cache_name, refresh=False):
    """Return the body of `url`, from .cache/ when present. Retries 429/5xx with backoff."""
    path = CACHE / cache_name
    if path.exists() and not refresh:
        return path.read_text(encoding="utf-8")
    error = None
    for attempt in range(MAX_TRIES):
        if attempt:
            time.sleep(2**attempt + random.random())
        try:
            resp = _session().get(url, timeout=30)
        except requests.RequestException as exc:
            error = exc
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            error = f"HTTP {resp.status_code}"
            continue
        resp.raise_for_status()
        resp.encoding = "utf-8"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(resp.text, encoding="utf-8")
        tmp.replace(path)
        return resp.text
    raise RuntimeError(f"{url} failed after {MAX_TRIES} tries: {error}")


def club_index(refresh=False):
    """Every club crunch.com lists: id, name, type, status, address, coordinates."""
    return json.loads(get_cached(f"{BASE}/crunch_core/clubs", "clubs.json", refresh))


def club_url(slug):
    return f"{BASE}/locations/{slug}"


class _PageParser(HTMLParser):
    """Collects the embedded club object, the JSON-LD blocks and the visible text."""

    def __init__(self):
        super().__init__()
        self.props, self.json_ld, self.text = None, [], []
        self._skip = self._in_json_ld = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("data-react-class") == "LocationStep":
            self.props = attrs["data-react-props"]
        if tag in ("script", "style"):
            self._skip = True
            self._in_json_ld = attrs.get("type") == "application/ld+json"

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = self._in_json_ld = False

    def handle_data(self, data):
        if self._in_json_ld:
            self.json_ld.append(data)
        elif not self._skip:
            self.text.append(data)


def club_detail(slug, refresh=False):
    """Amenities, plans, FAQs and visible text for one club.

    Most pages embed a full club object. Clubs with online sales switched off do not,
    so their amenities come from the page's JSON-LD block instead.
    """
    parser = _PageParser()
    parser.feed(get_cached(club_url(slug), f"pages/{slug}.html", refresh))
    text = " ".join(" ".join(parser.text).split())
    if parser.props:
        return {**json.loads(parser.props)["club"], "page_text": text}
    for block in parser.json_ld:
        data = json.loads(block)
        for node in data.get("@graph", [data]):
            if "amenityFeature" in node:
                return {"amenities": node["amenityFeature"], "plans": [], "faqs": [],
                        "page_text": text}
    raise RuntimeError(f"No amenity data found on {club_url(slug)}")


def club_details(slugs, refresh=False):
    with ThreadPoolExecutor(WORKERS) as pool:
        return dict(zip(slugs, pool.map(lambda s: club_detail(s, refresh), slugs)))
