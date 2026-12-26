"""Offline-first geocoding engine (overrides -> JSON cache -> Nominatim).

Strictly for pipeline/CLI use. Never import or call this from app.py at runtime.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DEFAULT_USER_AGENT = "stemcompass-pipeline/1.0 (https://github.com/Anjaney10/stemcompass)"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"


@dataclass(frozen=True)
class GeocodeResult:
    lat: float
    lon: float
    precision: str
    source: str
    city: str = ""
    country: str = ""
    region: str = ""


def _norm_key(query: str) -> str:
    return " ".join((query or "").strip().lower().split())


def load_json_dict(path: str | Path) -> dict[str, dict]:
    """Load a JSON object mapping lookup keys to geocode entries."""
    file_path = Path(path)
    if not file_path.exists():
        return {}
    data = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{file_path}: expected top-level JSON object")
    return {_norm_key(k): v for k, v in data.items() if isinstance(v, dict)}


def save_json_dict(path: str | Path, data: dict[str, dict]) -> None:
    """Persist cache deterministically with sorted keys and LF newlines."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = {_norm_key(k): v for k, v in sorted(data.items(), key=lambda kv: _norm_key(kv[0]))}
    file_path.write_text(json.dumps(normalized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _default_nominatim_fetcher(query: str, user_agent: str, timeout: float = 10.0) -> dict | None:
    params = urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 1})
    req = urllib.request.Request(
        f"{NOMINATIM_SEARCH_URL}?{params}",
        headers={"User-Agent": user_agent, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(payload, list) or not payload:
        return None
    top = payload[0]
    try:
        lat = float(top["lat"])
        lon = float(top["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return {"lat": round(lat, 5), "lon": round(lon, 5), "precision": "city"}


def _entry_to_result(entry: dict, source: str, default_precision: str = "city") -> GeocodeResult | None:
    try:
        lat = float(entry["lat"])
        lon = float(entry["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return GeocodeResult(
        lat=lat,
        lon=lon,
        precision=str(entry.get("precision") or default_precision),
        source=source,
        city=str(entry.get("city") or ""),
        country=str(entry.get("country") or ""),
        region=str(entry.get("region") or ""),
    )


class OfflineGeocoder:
    """Resolve locations using override -> cache -> optional rate-limited Nominatim."""

    def __init__(
        self,
        overrides_path: str | Path = "data/geocode_overrides.json",
        cache_path: str | Path = "data/geocode_cache.json",
        *,
        allow_network: bool = False,
        min_interval_seconds: float = 1.0,
        user_agent: str = DEFAULT_USER_AGENT,
        fetcher: Callable[[str], dict | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.overrides_path = Path(overrides_path)
        self.cache_path = Path(cache_path)
        self.allow_network = allow_network
        self.min_interval_seconds = min_interval_seconds
        self.user_agent = user_agent
        self._fetcher = fetcher or (lambda q: _default_nominatim_fetcher(q, self.user_agent))
        self._clock = clock
        self._sleeper = sleeper
        self._last_request_ts: float | None = None
        self._cache_dirty = False

        self.overrides: dict[str, dict] = load_json_dict(self.overrides_path)
        self.cache: dict[str, dict] = load_json_dict(self.cache_path)

    def lookup(self, query: str) -> GeocodeResult | None:
        """Resolve a location string without throwing on network errors."""
        key = _norm_key(query)
        if not key:
            return None

        if key in self.overrides:
            return _entry_to_result(self.overrides[key], source="override", default_precision="institute")

        if key in self.cache:
            return _entry_to_result(self.cache[key], source="cache", default_precision="city")

        if not self.allow_network:
            return None

        if self._last_request_ts is not None:
            elapsed = self._clock() - self._last_request_ts
            wait = self.min_interval_seconds - elapsed
            if wait > 0:
                self._sleeper(wait)

        self._last_request_ts = self._clock()
        entry = self._fetcher(query.strip())
        if not entry:
            return None
        result = _entry_to_result(entry, source="nominatim", default_precision="city")
        if result is None:
            return None

        cache_record: dict[str, object] = {
            "lat": result.lat,
            "lon": result.lon,
            "precision": result.precision,
        }
        if result.city:
            cache_record["city"] = result.city
        if result.country:
            cache_record["country"] = result.country
        if result.region:
            cache_record["region"] = result.region
        self.cache[key] = cache_record
        self._cache_dirty = True
        return result

    def save_cache(self) -> None:
        """Write cache to disk only if new entries were added."""
        if self._cache_dirty:
            save_json_dict(self.cache_path, self.cache)
            self._cache_dirty = False
