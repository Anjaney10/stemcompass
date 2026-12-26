"""Adapter for zapplyjobs/Research-Internships-for-Undergraduates raw Markdown."""

from __future__ import annotations

import re
from datetime import date

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import SourceAdapter, attach_location

SOURCE_URL = (
    "https://raw.githubusercontent.com/zapplyjobs/"
    "Research-Internships-for-Undergraduates/main/README.md"
)

_SKIP_SECTIONS = frozenset({"website & autofill extension", "explore around", "more resources", "contributors", "data & reuse"})
_BULLET_LINK_RE = re.compile(r"^\s*[-*]\s+(.*)$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

_REGION_MAP = {
    "north america": "North America",
    "europe": "Europe",
    "asia": "Asia",
    "middle east": "Middle East",
    "australia & oceania": "Oceania",
    "oceania": "Oceania",
    "south america": "South America",
    "africa": "Africa",
    "worldwide": "Global",
}

_COUNTRY_ALIASES = {
    "usa": "USA",
    "united kingdom": "UK",
    "uae": "UAE",
    "multiple countries": "Multiple",
    "global programs for indian students": "Global",
}

# Known misplaced items in the upstream README where text explicitly names a different country.
_EXPLICIT_GEO_HINTS: tuple[tuple[str, str, str], ...] = (
    ("warwick", "country:uk", "UK"),
    ("caltech", "caltech", "USA"),
    ("jpl.nasa.gov", "caltech", "USA"),
    ("lpi.usra.edu", "houston usa", "USA"),
    ("cmu.edu", "pittsburgh usa", "USA"),
    ("princeton.edu", "princeton usa", "USA"),
    ("wustl.edu", "st louis usa", "USA"),
    ("indiana.edu", "bloomington usa", "USA"),
    ("ucdavis.edu", "davis usa", "USA"),
    ("purdue.edu", "west lafayette usa", "USA"),
    ("ualberta.ca", "edmonton canada", "Canada"),
    ("hzdr.de", "dresden germany", "Germany"),
    ("aei.mpg.de", "potsdam germany", "Germany"),
    ("mpi-sws.org", "mpi sws saarbruecken", "Germany"),
    ("ox.ac.uk", "oxford uk", "UK"),
    ("ethz.ch", "eth zurich", "Switzerland"),
    ("epfl.ch", "epfl", "Switzerland"),
    ("cern", "cern", "Switzerland"),
    ("stanford.edu", "stanford usa", "USA"),
    ("rockefeller.edu", "rockefeller university", "USA"),
    ("santafe.edu", "santa fe institute", "USA"),
    ("berkeley.edu", "uc berkeley eecs", "USA"),
    ("ucla.edu", "ucla ipam", "USA"),
    ("usc.edu", "usc ict", "USA"),
    ("stsci.edu", "space telescope science institute", "USA"),
    ("asu.edu", "arizona state university", "USA"),
    ("rwth-aachen.de", "rwth aachen", "Germany"),
    ("imprs-ls.opencampus.net", "max planck institute of neurobiology", "Germany"),
)


class ZapplyResearchAdapter(SourceAdapter):
    name = "zapply_research"
    url = SOURCE_URL
    description = "Curated global undergraduate research internships (GitHub raw Markdown)."

    def parse(
        self,
        raw_text: str,
        geocoder: OfflineGeocoder,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, str]]:
        _ = reference_date
        rows: list[dict[str, str]] = []
        current_region = ""
        current_country = ""
        in_skip_section = True

        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("## "):
                sec = normalize.clean_whitespace(_HTML_TAG_RE.sub("", stripped[3:])).strip("* ")
                sec_l = sec.lower()
                if sec_l in _SKIP_SECTIONS:
                    in_skip_section = True
                    current_region = ""
                    current_country = ""
                elif sec_l in _REGION_MAP:
                    in_skip_section = False
                    current_region = _REGION_MAP[sec_l]
                    current_country = ""
                else:
                    in_skip_section = True
                continue

            if in_skip_section:
                continue

            if stripped.startswith("#### "):
                raw_country = normalize.clean_whitespace(
                    _HTML_TAG_RE.sub("", stripped[5:])
                )
                # Strip leading globe/map emoji characters.
                raw_country = re.sub(r"^[^\w]+", "", raw_country).strip()
                current_country = _COUNTRY_ALIASES.get(raw_country.lower(), raw_country)
                continue

            bullet = _BULLET_LINK_RE.match(line)
            if not bullet:
                continue
            body = bullet.group(1)
            link_match = _MD_LINK_RE.search(body)
            if not link_match:
                continue

            link_text = normalize.clean_whitespace(link_match.group(1))
            url = normalize.repair_url(link_match.group(2))
            if not url or any(bad in url.lower() for bad in ("discord.gg", "linkedin.com/company", "github.com/zapply")):
                continue

            plain_body = normalize.clean_whitespace(_MD_LINK_RE.sub(r"\1", body))
            title = link_text
            # If the link is wrapped inside a descriptive prefix (e.g. "School - [Program](url)"),
            # keep a readable combined title when link_text is short.
            if len(title) < 6 and len(plain_body) >= 6:
                title = plain_body[:100]

            row = schema.empty_row()
            row["title"] = title
            row["type"] = normalize.normalize_type("", title)
            row["degree_levels"] = "Undergrad"
            row["subjects"] = normalize.normalize_subjects(plain_body) or "Interdisciplinary"
            row["scope"] = "International" if current_country not in {"India"} else "National"
            if current_country in {"Global", "Multiple"}:
                row["scope"] = "Global"
            row["mode"] = "Onsite"
            row["deadline_status"] = "unknown"
            row["description"] = plain_body
            row["url"] = url
            row["source"] = self.name
            row["manual_override"] = "false"
            row["http_status"] = "unchecked"

            lower_ctx = f"{title} {plain_body} {url}".lower()
            if "only for us citizens" in lower_ctx:
                row["eligibility"] = "US Citizens / Permanent Residents"
                row["scope"] = "National"
            elif "indian students" in lower_ctx or "only for indians" in lower_ctx:
                row["eligibility"] = "Open to Indian students (verify full eligibility)"

            if "application closed" in lower_ctx:
                row["notes"] = "Marked closed in upstream README snapshot."

            geo_hint = ""
            country_hint = current_country
            for needle, hint_key, override_country in _EXPLICIT_GEO_HINTS:
                if needle in lower_ctx:
                    geo_hint = hint_key
                    country_hint = override_country
                    break

            if country_hint in {"Global", "Multiple"} and not geo_hint:
                row["country"] = country_hint
                row["region"] = current_region or "Global"
                row["location_precision"] = "global"
            else:
                attach_location(row, geocoder, geo_hint, country_hint=country_hint)
                if not row["region"] and current_region:
                    row["region"] = current_region

            row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
            rows.append(row)

        return rows
