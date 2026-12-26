"""Adapter for OpportunitiesCircle public RSS feed (filtered to STEM-compatible calls)."""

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

SOURCE_URL = "https://www.opportunitiescircle.com/feed/"

_ALLOW_CATEGORIES = frozenset(
    {
        "scholarships",
        "masters scholarships",
        "phd scholarships",
        "undergraduate scholarship",
        "internships",
        "international internships",
        "exchange programs",
        "fellowships",
    }
)
_EXCLUDE_TERMS = ("mba", "prize", "competition", "online course", "free course", "conference", "arts ", "humanities")


class OpportunitiesCircleRssAdapter(SourceAdapter):
    name = "opportunities_circle_rss"
    url = SOURCE_URL
    description = "Recent global scholarships, internships & exchange calls from OpportunitiesCircle RSS."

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

            if not title or not (cats_l & _ALLOW_CATEGORIES):
                continue
            combined_l = f"{title_l} {' '.join(cats_l)}"
            if any(term in combined_l for term in _EXCLUDE_TERMS):
                continue

            url = normalize.repair_url(item.findtext("link"))
            if not url:
                continue
            desc = strip_html(item.findtext("description"))

            row = schema.empty_row()
            row["title"] = title
            if "internship" in combined_l:
                row["type"] = "Internship"
            elif "fellowship" in combined_l:
                row["type"] = "Fellowship"
            elif "phd" in combined_l:
                row["type"] = "PhD Scholarship"
            elif "exchange" in combined_l:
                row["type"] = "Research Program"
            else:
                row["type"] = "Scholarship"

            row["degree_levels"] = normalize.normalize_degree_levels(f"{title} {' '.join(cats)} {desc}") or "Any"
            row["subjects"] = normalize.normalize_subjects(f"{title} {desc}") or "Interdisciplinary"
            row["scope"] = "International"
            row["mode"] = "Online" if "online" in title_l else "Onsite"
            if "fully funded" in combined_l:
                row["funding_details"] = "Fully funded (check official call)"
            elif "paid" in combined_l:
                row["stipend"] = "Paid (check official call)"

            # Extract simple month-year tag if present in categories (e.g. "feb 2027").
            month_cats = [
                c
                for c in cats
                if any(m in c.lower() for m in ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))
            ]
            if month_cats:
                row["deadline_cycle"] = month_cats[0]
                row["deadline_status"] = "recurring_estimate"
            else:
                row["deadline_status"] = "unknown"

            row["description"] = desc[:400]
            row["url"] = url
            row["source"] = self.name
            row["manual_override"] = "false"
            row["http_status"] = "unchecked"

            country_hint = infer_country_from_text(f"{title} {' '.join(cats)}")
            if country_hint:
                attach_location(row, geocoder, country_hint=country_hint)
            else:
                row["country"] = "Multiple"
                row["region"] = "Global"
                row["location_precision"] = "global"

            row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
            rows.append(row)

        return rows
