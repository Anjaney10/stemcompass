"""Multi-facet filtering and view-specific selectors for stemcompass."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

_KEYWORD_FIELDS: tuple[str, ...] = (
    "title",
    "institute",
    "subjects",
    "sub_discipline",
    "country",
    "region",
    "city",
    "description",
    "eligibility",
    "stipend",
    "funding_details",
    "deadline_cycle",
    "notes",
)


@dataclass(frozen=True)
class FilterCriteria:
    types: tuple[str, ...] = ()
    degree_levels: tuple[str, ...] = ()
    subjects: tuple[str, ...] = ()
    countries: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    modes: tuple[str, ...] = ()
    funding_only: bool = False
    deadline_statuses: tuple[str, ...] = ()
    sop_required: str = ""
    lor_required: str = ""
    prof_acceptance_required: str = ""
    closing_soon_only: bool = False
    keyword: str = ""


def _matches_keyword(record: Mapping[str, Any], keyword_lower: str) -> bool:
    tokens = [tok for tok in keyword_lower.split() if tok]
    if not tokens:
        return True
    haystack = " ".join(str(record.get(field) or "") for field in _KEYWORD_FIELDS).lower()
    return all(tok in haystack for tok in tokens)


def filter_opportunities(
    records: Sequence[Mapping[str, Any]],
    criteria: FilterCriteria,
) -> list[dict[str, Any]]:
    """Apply AND across facets and OR within each multi-select facet."""
    types_set = set(criteria.types)
    degrees_set = set(criteria.degree_levels)
    subjects_set = set(criteria.subjects)
    countries_set = set(criteria.countries)
    regions_set = set(criteria.regions)
    modes_set = set(criteria.modes)
    statuses_set = set(criteria.deadline_statuses)
    kw_lower = criteria.keyword.strip().lower()

    results: list[dict[str, Any]] = []
    for rec in records:
        if types_set and rec.get("type") not in types_set:
            continue
        if degrees_set and not (set(rec.get("degree_list") or []) & degrees_set):
            continue
        if subjects_set and not (set(rec.get("subject_list") or []) & subjects_set):
            continue
        if countries_set and rec.get("country") not in countries_set:
            continue
        if regions_set and rec.get("region") not in regions_set:
            continue
        if modes_set and rec.get("mode") not in modes_set:
            continue
        if criteria.funding_only and not rec.get("has_funding"):
            continue
        if statuses_set and rec.get("deadline_status") not in statuses_set:
            continue
        if criteria.sop_required and rec.get("sop_required") != criteria.sop_required:
            continue
        if criteria.lor_required and rec.get("lor_required") != criteria.lor_required:
            continue
        if (
            criteria.prof_acceptance_required
            and rec.get("prof_acceptance_required") != criteria.prof_acceptance_required
        ):
            continue
        if criteria.closing_soon_only and not rec.get("is_closing_soon"):
            continue
        if kw_lower and not _matches_keyword(rec, kw_lower):
            continue
        results.append(dict(rec))
    return results


def closing_soon_opportunities(
    records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return closing-soon records sorted soonest deadline first."""
    subset = [dict(r) for r in records if r.get("is_closing_soon")]
    subset.sort(key=lambda r: (int(r.get("days_until_deadline", 9999)), str(r.get("title") or "").lower()))
    return subset


def global_or_remote_opportunities(
    records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return Global, multi-country, or Online records sorted by title."""
    subset = [dict(r) for r in records if r.get("is_global_or_remote")]
    subset.sort(key=lambda r: (str(r.get("title") or "").lower(), str(r.get("country") or "").lower()))
    return subset
