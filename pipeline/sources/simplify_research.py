"""Adapter for SimplifyJobs/Summer2027-Internships listings.json (research subset only).

Filters the large daily tech-internship JSON down to active STEM research,
fellowship, quantum, robotics, bioinformatics, and computational science roles,
diversifying across employers and capping total entries so the map stays high-signal.
"""

from __future__ import annotations

import json
import re
from datetime import date

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import SourceAdapter, attach_location

SOURCE_URL = (
    "https://raw.githubusercontent.com/SimplifyJobs/"
    "Summer2027-Internships/dev/.github/scripts/listings.json"
)

_RESEARCH_KEYWORDS = (
    "research",
    "fellowship",
    "quantum",
    "robotics",
    "bioinformatics",
    "computational",
    "scientist",
    "ml research",
    "ai research",
    "photonics",
    "materials science",
    "biotech",
)
_EXCLUDE_TITLE_KEYWORDS = (
    "sales",
    "marketing",
    "hr ",
    "recruiter",
    "product manager",
    "business analyst",
    "account executive",
    "ux research",
    "user experience research",
    "market research",
)

_US_STATE_RE = re.compile(r",\s*[A-Z]{2}$")
_LOCATION_CITY_MAP: dict[str, str] = {
    "sf": "san francisco usa",
    "south sf": "san francisco usa",
    "san francisco, ca": "san francisco usa",
    "la": "ucla ipam",
    "los gatos, ca": "san jose usa",
    "nyc": "new york usa",
    "new york, ny": "new york usa",
    "united states": "country:usa",
    "seattle, wa": "seattle usa",
    "redmond, wa": "redmond usa",
    "bellevue, wa": "bellevue usa",
    "menlo park, ca": "menlo park usa",
    "santa clara, ca": "santa clara usa",
    "san jose, ca": "san jose usa",
    "palo alto, ca": "palo alto usa",
    "mountain view, ca": "mountain view usa",
    "los altos, ca": "los altos usa",
    "sunnyvale, ca": "sunnyvale usa",
    "cupertino, ca": "cupertino usa",
    "burlingame, ca": "burlingame usa",
    "milpitas, ca": "milpitas usa",
    "boston, ma": "boston usa",
    "cambridge, ma": "harvard stem cell institute",
    "lexington, ma": "lexington usa",
    "waltham, ma": "waltham usa",
    "san diego, ca": "uc san diego",
    "los angeles, ca": "ucla ipam",
    "pittsburgh, pa": "pittsburgh usa",
    "austin, tx": "austin usa",
    "chicago, il": "chicago usa",
    "atlanta, ga": "atlanta usa",
    "london, uk": "london uk",
    "toronto, on, canada": "toronto canada",
    "markham, on, canada": "markham canada",
    "vancouver, bc, canada": "mitacs globalink",
    "montreal, qc, canada": "montreal canada",
    "zurich, switzerland": "eth zurich",
    "munich, germany": "munich germany",
    "berlin, germany": "berlin germany",
    "amsterdam, netherlands": "amsterdam netherlands",
    "dublin, ireland": "dublin ireland",
    "paris, france": "paris france",
    "tokyo, japan": "tokyo japan",
    "singapore": "nus singapore",
}


def _map_degrees(raw_degrees: list[str] | None) -> str:
    if not raw_degrees:
        return ""
    joined = " ".join(str(d) for d in raw_degrees)
    return normalize.normalize_degree_levels(joined)


def _infer_subjects(title: str, category: str) -> str:
    combined = f"{category} {title}".lower()
    tags: list[str] = []
    if any(k in combined for k in ("ai", "ml", "machine learning", "nlp", "vision", "data scien")):
        tags.append("AI/ML")
    if any(k in combined for k in ("software", "comput", "systems", "algorithm", "cs")):
        tags.append("Computer Science")
    if any(k in combined for k in ("quantum", "photon", "physics")):
        tags.append("Physics")
    if any(k in combined for k in ("hardware", "microelectronics", "semiconductor", "chip", "fpga", "electrical", "sensor")):
        tags.append("Electrical/ECE")
    if any(k in combined for k in ("robotics", "autonomous", "control", "mechanical", "aerospace", "engineering")):
        tags.append("Engineering")
    if any(k in combined for k in ("bio", "genom", "pharma")):
        tags.append("Biology")
    if "material" in combined:
        tags.append("Materials")
    if "statist" in combined or "quant" in combined or "math" in combined:
        tags.append("Mathematics")
    if "geospatial" in combined or "climate" in combined or "earth" in combined:
        tags.append("Earth/Space")
    return schema.format_multi_value(tags or ["Computer Science"])


class SimplifyResearchAdapter(SourceAdapter):
    name = "simplify_research"
    url = SOURCE_URL
    description = "Active industry STEM research internships from SimplifyJobs Summer 2027 JSON."

    def __init__(self, *, max_items: int = 60, max_per_company: int = 2) -> None:
        self.max_items = max_items
        self.max_per_company = max_per_company

    def parse(
        self,
        raw_text: str,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, str]]:
        _ = reference_date
        payload = json.loads(raw_text)
        if not isinstance(payload, list):
            raise ValueError("Expected top-level JSON array from SimplifyJobs listings.json")

        candidates: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            if not item.get("active") or not item.get("is_visible", True):
                continue
            title = normalize.clean_whitespace(str(item.get("title") or ""))
            title_l = title.lower()
            if not title or any(bad in title_l for bad in _EXCLUDE_TITLE_KEYWORDS):
                continue
            if not any(kw in title_l for kw in _RESEARCH_KEYWORDS):
                continue
            url = normalize.repair_url(str(item.get("url") or ""))
            if not url:
                continue
            candidates.append(item)

        # Newest postings first, diversified across employers.
        candidates.sort(key=lambda i: int(i.get("date_posted") or 0), reverse=True)

        rows: list[dict[str, str]] = []
        company_counts: dict[str, int] = {}
        seen_keys: set[tuple[str, str]] = set()

        for item in candidates:
            company = normalize.clean_whitespace(str(item.get("company_name") or ""))
            title = normalize.clean_whitespace(str(item.get("title") or ""))
            comp_key = company.lower()
            if company_counts.get(comp_key, 0) >= self.max_per_company:
                continue
            dedup = (comp_key, title.lower())
            if dedup in seen_keys:
                continue

            url = normalize.repair_url(str(item.get("url") or ""))
            locations = [normalize.clean_whitespace(str(l)) for l in (item.get("locations") or []) if l]
            first_loc = locations[0] if locations else ""
            loc_l = first_loc.lower()

            row = schema.empty_row()
            row["title"] = f"{company} — {title}" if company and company.lower() not in title.lower() else title
            row["institute"] = company
            row["type"] = "Fellowship" if "fellowship" in title.lower() else "Internship"
            row["degree_levels"] = _map_degrees(item.get("degrees"))
            category = str(item.get("category") or "")
            row["subjects"] = _infer_subjects(title, category)
            row["sub_discipline"] = category
            row["scope"] = "International"
            row["mode"] = "Online" if "remote" in loc_l else "Onsite"
            terms = ", ".join(str(t) for t in (item.get("terms") or []) if t and str(t) != "N/A")
            row["timeline"] = terms or "Summer 2027"
            row["deadline_status"] = "open"
            row["deadline_cycle"] = "Rolling (active posting)"
            sponsorship = str(item.get("sponsorship") or "").strip()
            if sponsorship and sponsorship.lower() not in {"other", "none"}:
                row["eligibility"] = f"Sponsorship: {sponsorship}"
            row["description"] = (
                f"Active industry STEM research role at {company}"
                + (f" ({', '.join(locations[:3])})" if locations else "")
                + "."
            )
            row["url"] = url
            row["source"] = self.name
            row["manual_override"] = "false"
            row["http_status"] = "unchecked"

            if "remote" in loc_l:
                if "usa" in loc_l:
                    attach_location(row, geocoder, country_hint="USA")
                else:
                    row["country"] = "Global"
                    row["region"] = "Global"
                    row["location_precision"] = "global"
            else:
                geo_key = _LOCATION_CITY_MAP.get(loc_l, loc_l)
                country_hint = ""
                if _US_STATE_RE.search(first_loc) or "usa" in loc_l:
                    country_hint = "USA"
                elif "canada" in loc_l:
                    country_hint = "Canada"
                elif "uk" in loc_l or "united kingdom" in loc_l:
                    country_hint = "UK"
                elif "germany" in loc_l:
                    country_hint = "Germany"
                elif "switzerland" in loc_l:
                    country_hint = "Switzerland"
                attach_location(row, geocoder, geo_key, country_hint=country_hint)
                if not row["city"] and first_loc and row["location_precision"] == "country":
                    row["city"] = first_loc.split(",")[0].strip()

            row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
            rows.append(row)
            seen_keys.add(dedup)
            company_counts[comp_key] = company_counts.get(comp_key, 0) + 1
            if len(rows) >= self.max_items:
                break

        return rows
