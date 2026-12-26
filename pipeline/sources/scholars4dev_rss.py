"""Adapter for Scholars4Dev public RSS feed (skipping listicles & closed entries)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import (
    SourceAdapter,
    attach_location,
    infer_country_from_text,
    strip_html,
)

SOURCE_URL = "https://www.scholars4dev.com/feed/"

_SKIP_CATEGORIES = frozenset({"weekly roundup", "list of", "list of scholarships", "scholarship guides", "closed"})
_SKIP_TITLE_FRAGMENTS = ("new scholarships in", "top 10", "list of ", "scholarships in ")


class Scholars4DevRssAdapter(SourceAdapter):
    name = "scholars4dev_rss"
    url = SOURCE_URL
    description = "Recent international scholarships from Scholars4Dev public RSS feed."

    def parse(
        self,
        raw_text: str,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, str]]:
        _ = reference_date
        root = ET.fromstring(raw_text)
        rows: list[dict[str, str]] = []

        for item in root.findall(".//item"):
            title = normalize.clean_whitespace(item.findtext("title"))
            title_l = title.lower()
            cats = [normalize.clean_whitespace(c.text) for c in item.findall("category") if c.text]
            cats_l = {c.lower() for c in cats}

            if not title or cats_l & _SKIP_CATEGORIES:
                continue
            if any(frag in title_l for frag in _SKIP_TITLE_FRAGMENTS):
                continue

            url = normalize.repair_url(item.findtext("link"))
            if not url:
                continue
            desc = strip_html(item.findtext("description"))
            cats_text = " ".join(cats)
            combined = f"{title} {cats_text} {desc}"

            row = schema.empty_row()
            row["title"] = title
            if "phd" in combined.lower():
                row["type"] = "PhD Scholarship"
            else:
                row["type"] = "Scholarship"
            row["degree_levels"] = normalize.normalize_degree_levels(combined) or "Any"
            row["subjects"] = normalize.normalize_subjects(combined) or "Interdisciplinary"
            row["scope"] = "International"
            row["mode"] = "Online" if "online" in title_l else "Onsite"

            # Look for deadline category like "January-March Deadline".
            dl_cats = [c for c in cats if "deadline" in c.lower()]
            if dl_cats:
                row["deadline_cycle"] = dl_cats[0]
                row["deadline_status"] = "recurring_estimate"
            elif "annual" in cats_l:
                row["deadline_cycle"] = "Annual"
                row["deadline_status"] = "recurring_estimate"
            else:
                row["deadline_status"] = "unknown"

            row["description"] = desc[:400]
            row["url"] = url
            row["source"] = self.name
            row["manual_override"] = "false"
            row["http_status"] = "unchecked"

            country_hint = infer_country_from_text(f"{title} {cats_text}")
            if country_hint:
                attach_location(row, geocoder, country_hint=country_hint)
            else:
                row["country"] = "Multiple"
                row["region"] = "Global"
                row["location_precision"] = "global"

            row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
            rows.append(row)

        return rows
