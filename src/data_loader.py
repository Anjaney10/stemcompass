"""Pure-Python loader and derived-field enrichment for data/opportunities.csv."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from pipeline import schema

DEFAULT_CSV_PATH = Path("data/opportunities.csv")
DEFAULT_REPO_SLUG = "Anjaney10/stemcompass"
DEFAULT_CLOSING_SOON_DAYS = 60

_NO_FUNDING_VALUES = frozenset({"none", "no", "unpaid", "n/a", "nil", "-"})


def _parse_float(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _has_funding(stipend: str, funding_details: str) -> bool:
    for val in (stipend, funding_details):
        cleaned = (val or "").strip()
        if cleaned and cleaned.lower() not in _NO_FUNDING_VALUES:
            return True
    return False


def _freshness_label(http_status: str) -> str:
    st = (http_status or "").strip().lower()
    if st in {"ok", "redirect"}:
        return "verified"
    if st in {"broken_404", "broken_other"}:
        return "broken"
    if st == "blocked_or_gated":
        return "gated"
    if st == "network_error":
        return "error"
    return "unchecked"


def enrich_record(
    raw: Mapping[str, str],
    *,
    reference_date: date | None = None,
    closing_soon_days: int = DEFAULT_CLOSING_SOON_DAYS,
) -> dict[str, Any]:
    """Attach computed display/filter fields without mutating canonical column values."""
    today = reference_date or date.today()
    rec: dict[str, Any] = {col: (raw.get(col) or "").strip() for col in schema.COLUMNS}

    lat = _parse_float(rec["latitude"])
    lon = _parse_float(rec["longitude"])
    precision = rec["location_precision"].lower()

    rec["degree_list"] = schema.parse_multi_value(rec["degree_levels"])
    rec["subject_list"] = schema.parse_multi_value(rec["subjects"])
    rec["lat"] = lat
    rec["lon"] = lon
    rec["is_mappable"] = lat is not None and lon is not None and precision != "global"
    rec["is_global_or_remote"] = (
        precision == "global"
        or rec["scope"] == "Global"
        or rec["mode"] == "Online"
        or rec["country"] in {"Global", "Multiple"}
    )
    rec["has_funding"] = _has_funding(rec["stipend"], rec["funding_details"])

    days_left: int | None = None
    if rec["deadline_date"] and schema.is_valid_iso_date(rec["deadline_date"]):
        dl = date.fromisoformat(rec["deadline_date"])
        days_left = (dl - today).days
    rec["days_until_deadline"] = days_left
    rec["is_closing_soon"] = days_left is not None and 0 <= days_left <= closing_soon_days
    rec["data_freshness"] = _freshness_label(rec["http_status"])
    return rec


def load_opportunities(
    path: str | Path = DEFAULT_CSV_PATH,
    *,
    reference_date: date | None = None,
    closing_soon_days: int = DEFAULT_CLOSING_SOON_DAYS,
) -> list[dict[str, Any]]:
    """Read and enrich canonical opportunities CSV (zero network or Streamlit deps)."""
    rows = schema.read_opportunities_csv(path)
    return [
        enrich_record(r, reference_date=reference_date, closing_soon_days=closing_soon_days)
        for r in rows
    ]


def compute_kpis(
    records: Sequence[Mapping[str, Any]],
    *,
    shortlist_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, int]:
    """Compute top-level dashboard KPI metrics for a record list."""
    countries = {
        str(r.get("country") or "").strip()
        for r in records
        if str(r.get("country") or "").strip() not in {"", "Global", "Multiple"}
    }
    shortlisted = 0
    if shortlist_ids:
        shortlisted = sum(1 for r in records if r.get("id") in shortlist_ids)
    return {
        "total": len(records),
        "countries": len(countries),
        "closing_soon": sum(1 for r in records if r.get("is_closing_soon")),
        "funded": sum(1 for r in records if r.get("has_funding")),
        "mappable": sum(1 for r in records if r.get("is_mappable")),
        "global_or_remote": sum(1 for r in records if r.get("is_global_or_remote")),
        "shortlisted": shortlisted,
    }


def filter_options(records: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """Collect sorted unique facet values from loaded records for UI widgets."""
    types: set[str] = set()
    degrees: set[str] = set()
    subjects: set[str] = set()
    countries: set[str] = set()
    regions: set[str] = set()
    modes: set[str] = set()
    statuses: set[str] = set()

    for r in records:
        if r.get("type"):
            types.add(str(r["type"]))
        for d in r.get("degree_list") or []:
            degrees.add(str(d))
        for s in r.get("subject_list") or []:
            subjects.add(str(s))
        if r.get("country"):
            countries.add(str(r["country"]))
        if r.get("region"):
            regions.add(str(r["region"]))
        if r.get("mode"):
            modes.add(str(r["mode"]))
        if r.get("deadline_status"):
            statuses.add(str(r["deadline_status"]))

    return {
        "types": sorted(types),
        "degree_levels": sorted(degrees),
        "subjects": sorted(subjects),
        "countries": sorted(countries),
        "regions": sorted(regions),
        "modes": sorted(modes),
        "deadline_statuses": sorted(statuses),
    }
