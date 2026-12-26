"""Shared base interface and helpers for non-bypassing public source adapters."""

from __future__ import annotations

import html
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder

DEFAULT_USER_AGENT = "stemcompass-pipeline/1.0 (+https://github.com/Anjaney10/stemcompass)"
_TAG_RE = re.compile(r"<[^>]+>")

COUNTRY_FALLBACK_KEYS: dict[str, str] = {
    "usa": "country:usa",
    "united states": "country:usa",
    "us": "country:usa",
    "canada": "country:canada",
    "mexico": "country:mexico",
    "germany": "country:germany",
    "united kingdom": "country:uk",
    "uk": "country:uk",
    "switzerland": "country:switzerland",
    "france": "country:france",
    "spain": "country:spain",
    "finland": "country:finland",
    "austria": "country:austria",
    "turkey": "country:turkey",
    "russia": "country:russia",
    "netherlands": "country:netherlands",
    "denmark": "country:denmark",
    "sweden": "country:sweden",
    "norway": "country:norway",
    "italy": "country:italy",
    "ireland": "country:ireland",
    "japan": "country:japan",
    "south korea": "country:south korea",
    "korea": "country:south korea",
    "taiwan": "country:taiwan",
    "hong kong": "country:hong kong",
    "china": "country:china",
    "singapore": "country:singapore",
    "india": "country:india",
    "indonesia": "country:indonesia",
    "thailand": "country:thailand",
    "israel": "country:israel",
    "saudi arabia": "country:saudi arabia",
    "uae": "country:uae",
    "united arab emirates": "country:uae",
    "australia": "country:australia",
    "new zealand": "country:new zealand",
    "brazil": "country:brazil",
    "argentina": "country:argentina",
    "south africa": "country:south africa",
}

FetcherFn = Callable[[str], str]


def http_get_text(
    url: str,
    *,
    timeout: float = 20.0,
    max_bytes: int = 20_000_000,
    user_agent: str = DEFAULT_USER_AGENT,
) -> str:
    """Fetch UTF-8 text via plain HTTP GET without bypassing access controls."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json, application/rss+xml, text/plain, text/html, */*;q=0.5",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(max_bytes).decode("utf-8", errors="replace")


def strip_html(raw: str | None) -> str:
    """Convert small HTML fragments from RSS feeds into clean single-line text."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    stripped = _TAG_RE.sub(" ", unescaped)
    return normalize.clean_whitespace(html.unescape(stripped))


def infer_country_from_text(text: str) -> str:
    """Return the first canonical country name found in text, if any."""
    low = (text or "").lower()
    ordered = [
        ("united states", "USA"),
        ("united kingdom", "UK"),
        ("united arab emirates", "UAE"),
        ("saudi arabia", "Saudi Arabia"),
        ("south korea", "South Korea"),
        ("south africa", "South Africa"),
        ("new zealand", "New Zealand"),
        ("hong kong", "Hong Kong"),
        ("switzerland", "Switzerland"),
        ("netherlands", "Netherlands"),
        ("singapore", "Singapore"),
        ("australia", "Australia"),
        ("indonesia", "Indonesia"),
        ("argentina", "Argentina"),
        ("germany", "Germany"),
        ("finland", "Finland"),
        ("austria", "Austria"),
        ("denmark", "Denmark"),
        ("sweden", "Sweden"),
        ("norway", "Norway"),
        ("ireland", "Ireland"),
        ("canada", "Canada"),
        ("france", "France"),
        ("mexico", "Mexico"),
        ("taiwan", "Taiwan"),
        ("turkey", "Turkey"),
        ("russia", "Russia"),
        ("israel", "Israel"),
        ("brazil", "Brazil"),
        ("thailand", "Thailand"),
        ("india", "India"),
        ("japan", "Japan"),
        ("china", "China"),
        ("spain", "Spain"),
        ("italy", "Italy"),
        ("korea", "South Korea"),
        ("usa", "USA"),
        ("uk", "UK"),
        ("uae", "UAE"),
    ]
    for needle, canonical in ordered:
        if re.search(rf"\b{re.escape(needle)}\b", low):
            return canonical
    return ""


def attach_location(
    row: dict[str, str],
    geocoder: OfflineGeocoder,
    *hints: str,
    country_hint: str = "",
) -> None:
    """Populate city/country/region/lat/lon/precision from offline overrides/cache."""
    for hint in hints:
        cleaned = normalize.clean_whitespace(hint)
        if not cleaned:
            continue
        res = geocoder.lookup(cleaned)
        if res is not None:
            row["latitude"] = f"{res.lat:.4f}"
            row["longitude"] = f"{res.lon:.4f}"
            row["location_precision"] = res.precision
            if res.city:
                row["city"] = res.city
            if res.country:
                row["country"] = res.country
            if res.region:
                row["region"] = res.region
            return

    if country_hint:
        key = COUNTRY_FALLBACK_KEYS.get(country_hint.strip().lower())
        if key:
            res = geocoder.lookup(key)
            if res is not None:
                row["latitude"] = f"{res.lat:.4f}"
                row["longitude"] = f"{res.lon:.4f}"
                row["location_precision"] = "country"
                row["country"] = res.country or country_hint
                row["region"] = res.region or normalize.normalize_region(row["country"])
                return
        row["country"] = country_hint
        row["region"] = normalize.normalize_region(country_hint)
        if country_hint.lower() in {"global", "multiple"}:
            row["location_precision"] = "global"
            return

    if not row.get("location_precision"):
        row["location_precision"] = "unknown"


@dataclass
class SourceResult:
    source: str
    rows: list[dict[str, str]] = field(default_factory=list)
    error: str = ""


class SourceAdapter(ABC):
    """Base contract for every automated opportunity source adapter."""

    name: str
    url: str
    description: str

    @abstractmethod
    def parse(
        self,
        raw_text: str,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, str]]:
        """Parse raw fetched content into canonical schema-valid row dicts."""

    def fetch(
        self,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
        fetcher: FetcherFn | None = None,
    ) -> SourceResult:
        get_fn = fetcher or http_get_text
        try:
            raw_text = get_fn(self.url)
            rows = self.parse(raw_text, geocoder, reference_date=reference_date)
            return SourceResult(source=self.name, rows=rows)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, ET.ParseError, SyntaxError, KeyError) as exc:
            return SourceResult(source=self.name, error=f"{type(exc).__name__}: {exc}")
