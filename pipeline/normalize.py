"""Normalization helpers for transforming messy raw source values into schema format."""

from __future__ import annotations

import re
from datetime import date
from typing import Iterable

from pipeline import schema

_DOUBLED_URL_RE = re.compile(r"(https?://[^/\s]+/)(https?://.+)", re.IGNORECASE)
_ISO_SLASH_RE = re.compile(r"\b(\d{4})[/-](\d{1,2})[/-](\d{1,2})\b")
_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
_MONTH_DAY_YEAR_RE = re.compile(
    r"\b(" + "|".join(_MONTH_MAP.keys()) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
_DAY_MONTH_YEAR_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(_MONTH_MAP.keys()) + r")\.?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
_MONTH_NAME_RE = re.compile(
    r"\b(" + "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True)) + r")\.?\b",
    re.IGNORECASE,
)
_MONTH_NUM_TO_ABBR: dict[int, str] = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dec",
}

_COUNTRY_TO_REGION: dict[str, str] = {
    "USA": "North America",
    "United States": "North America",
    "Canada": "North America",
    "Mexico": "North America",
    "Germany": "Europe",
    "Switzerland": "Europe",
    "Austria": "Europe",
    "France": "Europe",
    "UK": "Europe",
    "United Kingdom": "Europe",
    "Finland": "Europe",
    "Spain": "Europe",
    "Netherlands": "Europe",
    "Sweden": "Europe",
    "Norway": "Europe",
    "Denmark": "Europe",
    "Italy": "Europe",
    "Belgium": "Europe",
    "Ireland": "Europe",
    "Poland": "Europe",
    "Czechia": "Europe",
    "Portugal": "Europe",
    "Greece": "Europe",
    "Hungary": "Europe",
    "Europe": "Europe",
    "India": "Asia",
    "Japan": "Asia",
    "Singapore": "Asia",
    "Hong Kong": "Asia",
    "Taiwan": "Asia",
    "China": "Asia",
    "South Korea": "Asia",
    "Malaysia": "Asia",
    "Thailand": "Asia",
    "Australia": "Oceania",
    "New Zealand": "Oceania",
    "Israel": "Middle East",
    "Saudi Arabia": "Middle East",
    "UAE": "Middle East",
    "United Arab Emirates": "Middle East",
    "Qatar": "Middle East",
    "Turkey": "Middle East",
    "Brazil": "South America",
    "Argentina": "South America",
    "Chile": "South America",
    "Colombia": "South America",
    "South Africa": "Africa",
    "Kenya": "Africa",
    "Egypt": "Africa",
    "Nigeria": "Africa",
    "Ghana": "Africa",
    "Morocco": "Africa",
    "Global": "Global",
    "Multiple": "Multiple",
}


def repair_url(raw: str | None) -> str:
    """Repair common URL typos (e.g. doubled scheme prefix) and normalize."""
    text = (raw or "").strip()
    if not text:
        return ""
    # Fix accidental concatenation like "https://www.cbs.ac.in/https://www.cbs.ac.in/..."
    doubled = _DOUBLED_URL_RE.match(text)
    if doubled:
        text = doubled.group(2)
    cleaned = schema.normalize_url(text)
    return cleaned if schema.is_valid_url(cleaned) else ""


def normalize_type(raw: str | None, title: str = "") -> str:
    """Map messy opportunity type labels into canonical schema.TYPES."""
    text = (raw or "").strip().lower()
    title_l = (title or "").lower()

    if text in {"internship", "summer internship", "research internship"}:
        return "Internship"
    if text in {"phd scholarship", "phd fellowship"}:
        return "PhD Scholarship" if "scholarship" in text else "Fellowship"
    if text in {"fellowship"}:
        return "Fellowship"
    if text in {"scholarship"}:
        return "Scholarship"
    if text in {"postdoc", "postdoctoral"}:
        return "Postdoc"
    if text in {"training", "training programme/school", "training + internship", "school"}:
        return "Training/School"
    if text in {"course", "short term course"}:
        return "Course"
    if text in {"project", "research program", "research programme"}:
        return "Research Program"

    # Fallback inference from title when type is blank or unrecognized.
    if "postdoc" in title_l:
        return "Postdoc"
    if "phd" in title_l and "scholarship" in title_l:
        return "PhD Scholarship"
    if "fellowship" in title_l:
        return "Fellowship"
    if "scholarship" in title_l:
        return "Scholarship"
    if "summer school" in title_l or "training" in title_l:
        return "Training/School"
    if "course" in title_l:
        return "Course"
    if "project" in title_l:
        return "Research Program"
    return "Internship"


def normalize_subjects(raw: str | None) -> str:
    """Extract canonical pipe-delimited STEM subjects from free text."""
    text = (raw or "").strip().lower()
    if not text or text in {"not mentioned", "not explicitly mentioned", "-", "n/a"}:
        return ""

    found: list[str] = []

    def _add(tag: str) -> None:
        if tag not in found:
            found.append(tag)

    # Check specific phrases first.
    if any(k in text for k in ("biology", "life science", "biotech", "genetics", "neuro")):
        _add("Biology")
    if any(k in text for k in ("biomedical", "cancer", "oncolog", "pharma", "stem cell", "medicine")):
        _add("Biomedical")
    if "chemistry" in text or "chemical" in text:
        _add("Chemistry")
    if any(k in text for k in ("physics", "gravitation", "astronomy", "astrophys", "quantum", "optics")):
        _add("Physics")
    if "math" in text or "cryptolog" in text or "statistic" in text:
        _add("Mathematics")
    if any(k in text for k in ("computer science", "computing", "software", "cs ")):
        _add("Computer Science")
    if re.search(r"\b(ai|ml|machine learning|deep learning|data science|artificial intelligence)\b", text):
        _add("AI/ML")
    if re.search(r"\b(ecs|ece|electrical|electronics)\b", text):
        _add("Electrical/ECE")
    if any(k in text for k in ("engineering", "mechanical", "aerospace", "civil")):
        _add("Engineering")
    if any(k in text for k in ("space science", "earth science", "geoscience", "remote sensing", "climate", "palaeo")):
        _add("Earth/Space")
    if "material" in text:
        _add("Materials")
    if "nonspecific" in text or "interdisciplinary" in text or "science and engineering" in text:
        _add("Interdisciplinary")

    if not found:
        if "arts" in text:
            return "Other"
        return ""
    return schema.format_multi_value(found)


def normalize_degree_levels(raw: str | None, eligibility: str = "") -> str:
    """Infer canonical pipe-delimited degree levels from year/eligibility text."""
    combined = f"{raw or ''} {eligibility or ''}".lower()
    if not combined.strip() or combined.strip() in {"not mentioned", "-"}:
        return ""

    levels: list[str] = []

    def _add(level: str) -> None:
        if level not in levels:
            levels.append(level)

    if any(
        tok in combined
        for tok in (
            "high school",
            "secondary school",
            "pre-university",
        )
    ):
        _add("High School")
    if any(
        tok in combined
        for tok in (
            "1st year",
            "2nd year",
            "3rd year",
            "4th year",
            "undergrad",
            "bachelor",
            "bsc",
            "b.sc",
            "btech",
            "b.tech",
            "bs/ms",
            "bs-ms",
            "ug ",
        )
    ):
        _add("Undergrad")
    if any(
        tok in combined
        for tok in (
            "5th year",
            "master",
            "msc",
            "m.sc",
            "mtech",
            "m.tech",
            "graduate student",
            "integrated",
            "pg ",
        )
    ):
        _add("Master's")
    if any(tok in combined for tok in ("phd", "ph.d", "doctoral", "doctorate")):
        _add("PhD")
    if "postdoc" in combined or "post-doc" in combined:
        _add("Postdoc")
    if re.search(r"\bany degree\b|\ball levels\b", combined):
        return "Any"

    return schema.format_multi_value(levels)


def normalize_scope(raw: str | None) -> str:
    """Normalize National/International/Global scope values."""
    text = (raw or "").strip().lower()
    if text == "national":
        return "National"
    if text == "international":
        return "International"
    if text == "global":
        return "Global"
    return ""


def normalize_mode(raw: str | None) -> str:
    """Normalize attendance mode values."""
    text = (raw or "").strip().lower()
    if not text or text in {"not mentioned", "not updated", "depends", "-"}:
        return ""
    if "both" in text or "hybrid" in text:
        return "Hybrid"
    if "online" in text or "remote" in text or "virtual" in text:
        return "Online"
    if "offline" in text or "onsite" in text or "in-person" in text or "in person" in text:
        return "Onsite"
    return ""


def normalize_tristate(raw: str | None) -> str:
    """Normalize SOP, LOR, and professor-acceptance strings to yes/no/varies/unknown."""
    text = (raw or "").strip().lower()
    if not text or text in {
        "-",
        "?",
        "not mentioned",
        "not mentoned",
        "no mention",
        "not specified",
        "not updated",
        "n/a",
        "limited (not mentioned",
    }:
        return "unknown"

    # Explicit "depends / optional / referred / preferred" phrases.
    if any(
        k in text
        for k in (
            "depends",
            "optional",
            "varies",
            "referred to suggested faculty",
        )
    ):
        return "varies"

    # Explicit "no" phrases (check before generic "yes" words like "contact").
    if (
        text == "no"
        or text.startswith("no,")
        or text.startswith("no ")
        or "do not need to contact" in text
        or "not necessary to contact" in text
        or "don't need to contact" in text
    ):
        return "no"

    # Positive indicators.
    if (
        text == "yes"
        or text.startswith("yes,")
        or text.startswith("yes ")
        or "lor" in text
        or "proposal" in text
        or "must search independently" in text
        or "in possession of an admission/acceptance letter" in text
        or "need to talk to" in text
        or "need to contact the faculty" in text
        or "directly mail the scientist" in text
    ):
        return "yes"

    return "unknown"


def normalize_region(country: str | None) -> str:
    """Map a canonical country label to its macro-region."""
    text = (country or "").strip()
    if not text:
        return ""
    if text in _COUNTRY_TO_REGION:
        return _COUNTRY_TO_REGION[text]
    lower_map = {k.lower(): v for k, v in _COUNTRY_TO_REGION.items()}
    return lower_map.get(text.lower(), "")


def _extract_dates(text: str) -> list[date]:
    found: list[date] = []
    for match in _ISO_SLASH_RE.finditer(text):
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            found.append(date(y, m, d))
        except ValueError:
            continue
    for match in _MONTH_DAY_YEAR_RE.finditer(text):
        m = _MONTH_MAP[match.group(1).lower()]
        d, y = int(match.group(2)), int(match.group(3))
        try:
            found.append(date(y, m, d))
        except ValueError:
            continue
    for match in _DAY_MONTH_YEAR_RE.finditer(text):
        d = int(match.group(1))
        m = _MONTH_MAP[match.group(2).lower()]
        y = int(match.group(3))
        try:
            found.append(date(y, m, d))
        except ValueError:
            continue
    # Deduplicate preserving order.
    deduped: list[date] = []
    for dt in found:
        if dt not in deduped:
            deduped.append(dt)
    return deduped


def _extract_months(text: str) -> list[str]:
    seen: list[str] = []
    for match in _MONTH_NAME_RE.finditer(text):
        abbr = _MONTH_NUM_TO_ABBR[_MONTH_MAP[match.group(1).lower()]]
        if abbr not in seen:
            seen.append(abbr)
    return seen


def parse_deadline(
    raw: str | None,
    *,
    reference_date: date | None = None,
) -> tuple[str, str, str]:
    """Parse free-text deadline into (deadline_date, deadline_cycle, deadline_status)."""
    text = (raw or "").strip()
    if not text or text in {"-", "n/a"}:
        return ("", "", "unknown")

    lower = text.lower()
    if "not updated" in lower or "tba" in lower or "check site" in lower:
        return ("", "", "unknown")
    if "terminated" in lower or "cancelled" in lower or "canceled" in lower:
        return ("", text, "unknown")
    if any(
        k in lower
        for k in (
            "throughout the year",
            "rolling",
            "no deadline",
            "open year-round",
            "open year round",
        )
    ):
        return ("", "Rolling", "rolling")

    today = reference_date or date.today()
    dates = _extract_dates(text)
    if len(dates) == 1:
        dt = dates[0]
        month_abbr = _MONTH_NUM_TO_ABBR[dt.month]
        if dt.year < today.year:
            # Historical cycle from a prior year — keep recurring window, clear stale exact date.
            return ("", f"Usually {month_abbr} (last recorded {dt.isoformat()})", "recurring_estimate")
        if dt >= today:
            return (dt.isoformat(), f"Usually {month_abbr}", "upcoming")
        return (dt.isoformat(), f"Usually {month_abbr}", "closed")

    if len(dates) >= 2:
        months = sorted({dt.month for dt in dates})
        month_labels = "/".join(_MONTH_NUM_TO_ABBR[m] for m in months)
        future_dates = sorted(dt for dt in dates if dt >= today)
        if future_dates:
            return (future_dates[0].isoformat(), f"Multiple cycles ({month_labels})", "upcoming")
        if any(dt.year == today.year for dt in dates):
            return (max(dates).isoformat(), f"Multiple cycles ({month_labels})", "closed")
        return ("", f"Multiple cycles ({month_labels})", "recurring_estimate")

    # Month-only or vague recurring descriptions (e.g. "Typically March", "Varies by country").
    months = _extract_months(text)
    if months:
        cycle = f"Usually {'–'.join(months)}" if len(months) == 2 else f"Usually {', '.join(months)}"
        return ("", cycle, "recurring_estimate")
    if "varies" in lower or "typically" in lower or "annual" in lower:
        return ("", text, "recurring_estimate")
    return ("", text, "unknown")


def clean_whitespace(value: str | None) -> str:
    """Collapse internal runs of whitespace and trim ends."""
    return re.sub(r"\s+", " ", (value or "").strip())


def merge_non_empty(items: Iterable[str], sep: str = " | ") -> str:
    """Join distinct non-empty cleaned strings."""
    seen: list[str] = []
    for item in items:
        cleaned = clean_whitespace(item)
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return sep.join(seen)
