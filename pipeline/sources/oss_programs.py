"""Adapter for deepanshu1422/List-Of-Open-Source-Internships-Programs raw Markdown table."""

from __future__ import annotations

import re
from datetime import date

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import SourceAdapter

SOURCE_URL = (
    "https://raw.githubusercontent.com/deepanshu1422/"
    "List-Of-Open-Source-Internships-Programs/master/README.md"
)

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_SKIP_NAMES = frozenset({"hacktoberfest", "24 pull requests", "advent of code", "codeforces", "30 days coding"})


class OpenSourceProgramsAdapter(SourceAdapter):
    name = "oss_programs"
    url = SOURCE_URL
    description = "Major paid open-source mentorship & internship programs (GitHub Markdown table)."

    def parse(
        self,
        raw_text: str,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, str]]:
        _ = (geocoder, reference_date)
        rows: list[dict[str, str]] = []
        in_major_section = False

        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("## "):
                in_major_section = "major open source programs" in stripped.lower()
                continue
            if not in_major_section or not stripped.startswith("|"):
                continue

            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) < 6:
                continue
            if cells[0].lower() == "name" or set(cells[0]) <= {"-", ":", " "}:
                continue

            name_match = _MD_LINK_RE.search(cells[0])
            if not name_match:
                continue
            title = normalize.clean_whitespace(name_match.group(1))
            if title.lower() in _SKIP_NAMES:
                continue
            url = normalize.repair_url(name_match.group(2))
            if not url:
                continue

            stipend_raw = normalize.clean_whitespace(_MD_LINK_RE.sub(r"\1", cells[1]))
            timeline_raw = normalize.clean_whitespace(_MD_LINK_RE.sub(r"\1", cells[2]))
            elig_raw = normalize.clean_whitespace(_MD_LINK_RE.sub(r"\1", cells[3]))
            focus_raw = normalize.clean_whitespace(_MD_LINK_RE.sub(r"\1", cells[5]))

            row = schema.empty_row()
            row["title"] = title
            row["type"] = "Fellowship" if "fellowship" in title.lower() else "Internship"
            row["degree_levels"] = normalize.normalize_degree_levels(elig_raw) or "Any"
            row["subjects"] = normalize.normalize_subjects(f"computer science {focus_raw}") or "Computer Science"
            row["sub_discipline"] = focus_raw
            row["scope"] = "Global"
            row["mode"] = "Online"
            row["country"] = "Global"
            row["region"] = "Global"
            row["location_precision"] = "global"
            row["deadline_cycle"] = timeline_raw
            row["deadline_status"] = "recurring_estimate" if timeline_raw else "unknown"
            row["timeline"] = timeline_raw
            row["stipend"] = "Paid stipend (see official site)" if stipend_raw.lower() == "yes" else stipend_raw
            row["eligibility"] = elig_raw
            row["description"] = f"Open-source STEM/CS program focusing on {focus_raw}." if focus_raw else "Remote open-source mentorship program."
            row["url"] = url
            row["source"] = self.name
            row["manual_override"] = "false"
            row["http_status"] = "unchecked"
            row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
            rows.append(row)

        return rows
