"""Validate GitHub Issue Form payloads and prepare safe PR patches for opportunities.csv.

Examples:
    python3 -m pipeline.issue_to_pr --kind submit --body-file body.md --report-path pr.md
    python3 -m pipeline.issue_to_pr --kind report --body-file body.md --report-path pr.md
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Mapping, Sequence

from pipeline import merge, normalize, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import attach_location

_HEADING_RE = re.compile(r"^###\s+(.+?)\s*$")
_CHECKBOX_RE = re.compile(r"^\s*-\s*\[([xX ])\]\s*(.+?)\s*$")

_SUBMIT_LABELS: dict[str, str] = {
    "opportunity title": "title",
    "institute / organization": "institute",
    "official url": "url",
    "opportunity type": "type",
    "degree levels": "degree_levels",
    "stem subjects": "subjects",
    "scope": "scope",
    "mode": "mode",
    "country": "country",
    "city": "city",
    "deadline date": "deadline_date",
    "deadline cycle": "deadline_cycle",
    "deadline status": "deadline_status",
    "stipend / award": "stipend",
    "funding details": "funding_details",
    "eligibility": "eligibility",
    "program timeline": "timeline",
    "sop required": "sop_required",
    "lor required": "lor_required",
    "professor acceptance required": "prof_acceptance_required",
    "description": "description",
}

_REPORT_LABELS: dict[str, str] = {
    "opportunity id": "opp_id",
    "opportunity title": "opp_title",
    "issue category": "issue_kind",
    "details / correction": "details",
    "evidence url": "evidence_url",
}


@dataclass
class IssueActionResult:
    ok: bool
    kind: str
    errors: list[str] = field(default_factory=list)
    row_id: str = ""
    summary_md: str = ""
    updated_rows: list[dict[str, str]] = field(default_factory=list)


def parse_issue_form(body: str) -> dict[str, str]:
    """Parse GitHub Issue Form markdown ('### Label\\n\\nValue') into a lowercase-keyed dict."""
    sections: dict[str, list[str]] = {}
    current_label: str | None = None
    for line in (body or "").splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            current_label = heading.group(1).strip().lower()
            sections[current_label] = []
            continue
        if current_label is not None:
            sections[current_label].append(line)

    parsed: dict[str, str] = {}
    for label, lines in sections.items():
        text = "\n".join(lines).strip()
        if not text or text == "_No response_":
            parsed[label] = ""
        else:
            parsed[label] = text
    return parsed


def _parse_multi_field(raw: str) -> str:
    if not raw:
        return ""
    checkbox_hits: list[str] = []
    saw_checkbox = False
    for line in raw.splitlines():
        m = _CHECKBOX_RE.match(line)
        if m:
            saw_checkbox = True
            if m.group(1).lower() == "x":
                checkbox_hits.append(m.group(2).strip())
    if saw_checkbox:
        return schema.format_multi_value(checkbox_hits)
    # Support comma- or pipe-separated fallback.
    sep = "|" if "|" in raw else ","
    return schema.format_multi_value(part.strip() for part in raw.split(sep))


def apply_submission_issue(
    body: str,
    existing_rows: Sequence[Mapping[str, str]],
    geocoder: OfflineGeocoder,
    *,
    issue_number: str = "",
    reference_date: date | None = None,
) -> IssueActionResult:
    """Validate a community submission issue and append it if unique & schema-valid."""
    parsed = parse_issue_form(body)
    fields: dict[str, str] = {}
    for label, field_name in _SUBMIT_LABELS.items():
        fields[field_name] = parsed.get(label, "")

    errors: list[str] = []
    title = normalize.clean_whitespace(fields.get("title"))
    if not title:
        errors.append("Missing required field: Opportunity Title")

    raw_url = fields.get("url", "")
    url = normalize.repair_url(raw_url)
    if not url:
        errors.append(f"Invalid or missing Official URL: {raw_url!r}")

    opp_type = fields.get("type", "").strip()
    if opp_type not in schema.TYPES:
        errors.append(
            f"Invalid Opportunity Type {opp_type!r}; allowed: {', '.join(sorted(schema.TYPES))}"
        )

    if errors:
        return IssueActionResult(
            ok=False,
            kind="submit",
            errors=errors,
            summary_md=_format_error_md("Community Submission Rejected", errors),
        )

    row = schema.empty_row()
    row["title"] = title
    row["institute"] = normalize.clean_whitespace(fields.get("institute"))
    row["url"] = url
    row["type"] = opp_type
    row["degree_levels"] = _parse_multi_field(fields.get("degree_levels", ""))
    row["subjects"] = _parse_multi_field(fields.get("subjects", ""))
    row["scope"] = fields.get("scope", "").strip()
    row["mode"] = fields.get("mode", "").strip()
    row["deadline_date"] = fields.get("deadline_date", "").strip()
    row["deadline_cycle"] = normalize.clean_whitespace(fields.get("deadline_cycle"))
    row["deadline_status"] = fields.get("deadline_status", "").strip() or "unknown"
    row["stipend"] = normalize.clean_whitespace(fields.get("stipend"))
    row["funding_details"] = normalize.clean_whitespace(fields.get("funding_details"))
    row["eligibility"] = normalize.clean_whitespace(fields.get("eligibility"))
    row["timeline"] = normalize.clean_whitespace(fields.get("timeline"))
    row["sop_required"] = fields.get("sop_required", "").strip() or "unknown"
    row["lor_required"] = fields.get("lor_required", "").strip() or "unknown"
    row["prof_acceptance_required"] = fields.get("prof_acceptance_required", "").strip() or "unknown"
    row["description"] = normalize.clean_whitespace(fields.get("description"))
    row["source"] = "community_issue"
    row["manual_override"] = "true"
    row["http_status"] = "unchecked"
    row["last_verified"] = (reference_date or date.today()).isoformat()
    if issue_number:
        row["notes"] = f"Submitted via GitHub issue #{issue_number}."

    country = normalize.clean_whitespace(fields.get("country"))
    city = normalize.clean_whitespace(fields.get("city"))
    if country.lower() in {"global", "multiple"}:
        row["country"] = "Global" if country.lower() == "global" else "Multiple"
        row["region"] = "Global"
        row["city"] = ""
        row["location_precision"] = "global"
    else:
        attach_location(
            row,
            geocoder,
            f"{city} {country}".strip(),
            city,
            row["institute"],
            country_hint=country,
        )
        if city and not row["city"]:
            row["city"] = city
        if country and not row["country"]:
            row["country"] = country
            row["region"] = row["region"] or normalize.normalize_region(country)

    row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
    row_errors = schema.validate_row(row)
    if row_errors:
        return IssueActionResult(
            ok=False,
            kind="submit",
            errors=row_errors,
            summary_md=_format_error_md("Community Submission Rejected", row_errors),
        )

    merged, report = merge.merge_opportunities(existing_rows, [row])
    if not report.added:
        msg = f"Entry appears to duplicate an existing record matching URL or title/institute: {url}"
        return IssueActionResult(
            ok=False,
            kind="submit",
            errors=[msg],
            summary_md=_format_error_md("Community Submission Skipped (Duplicate)", [msg]),
        )

    dataset_errors = schema.validate_dataset(merged)
    if dataset_errors:
        return IssueActionResult(
            ok=False,
            kind="submit",
            errors=dataset_errors,
            summary_md=_format_error_md("Community Submission Rejected", dataset_errors),
        )

    merged.sort(
        key=lambda r: (
            r["source"] != "curated_seed",
            r["region"].lower(),
            r["country"].lower(),
            r["title"].lower(),
        )
    )
    summary = (
        f"## Community Submission: `{row['id']}`\n\n"
        f"- **Title:** {row['title']}\n"
        f"- **Type:** {row['type']}\n"
        f"- **Country / City:** {row['country'] or '—'} / {row['city'] or '—'}\n"
        f"- **Official URL:** {row['url']}\n"
        + (f"- **Source Issue:** #{issue_number}\n" if issue_number else "")
    )
    return IssueActionResult(
        ok=True,
        kind="submit",
        row_id=row["id"],
        summary_md=summary,
        updated_rows=merged,
    )


def apply_report_issue(
    body: str,
    existing_rows: Sequence[Mapping[str, str]],
    *,
    issue_number: str = "",
    reference_date: date | None = None,
) -> IssueActionResult:
    """Attach a dated review note for an outdated-info report without clobbering curated fields."""
    parsed = parse_issue_form(body)
    fields = {field_name: parsed.get(label, "") for label, field_name in _REPORT_LABELS.items()}

    opp_id = normalize.clean_whitespace(fields.get("opp_id"))
    issue_kind = normalize.clean_whitespace(fields.get("issue_kind")) or "Other"
    details = normalize.clean_whitespace(fields.get("details"))
    evidence_raw = fields.get("evidence_url", "").strip()

    errors: list[str] = []
    if not opp_id:
        errors.append("Missing required field: Opportunity ID")
    if not details:
        errors.append("Missing required field: Details / Correction")
    evidence_url = ""
    if evidence_raw:
        evidence_url = normalize.repair_url(evidence_raw)
        if not evidence_url:
            errors.append(f"Invalid Evidence URL: {evidence_raw!r}")

    if errors:
        return IssueActionResult(
            ok=False,
            kind="report",
            errors=errors,
            summary_md=_format_error_md("Outdated Report Rejected", errors),
        )

    updated = [{col: (r.get(col) or "").strip() for col in schema.COLUMNS} for r in existing_rows]
    target = next((r for r in updated if r["id"] == opp_id), None)
    if target is None:
        msg = f"Unknown Opportunity ID: '{opp_id}' (not found in data/opportunities.csv)"
        return IssueActionResult(
            ok=False,
            kind="report",
            errors=[msg],
            summary_md=_format_error_md("Outdated Report Rejected", [msg]),
        )

    today_iso = (reference_date or date.today()).isoformat()
    ref_tag = f"#{issue_number} " if issue_number else ""
    note_addition = f"[Report {ref_tag}{today_iso} · {issue_kind}] {details[:240]}"
    if evidence_url:
        note_addition += f" (ref: {evidence_url})"
    target["notes"] = normalize.merge_non_empty([target["notes"], note_addition], sep=" | ")

    dataset_errors = schema.validate_dataset(updated)
    if dataset_errors:
        return IssueActionResult(
            ok=False,
            kind="report",
            errors=dataset_errors,
            summary_md=_format_error_md("Outdated Report Rejected", dataset_errors),
        )

    summary = (
        f"## Outdated Info Report: `{target['id']}`\n\n"
        f"- **Title:** {target['title']}\n"
        f"- **Category:** {issue_kind}\n"
        f"- **Details:** {details}\n"
        + (f"- **Evidence URL:** {evidence_url}\n" if evidence_url else "")
        + (f"- **Source Issue:** #{issue_number}\n" if issue_number else "")
    )
    return IssueActionResult(
        ok=True,
        kind="report",
        row_id=target["id"],
        summary_md=summary,
        updated_rows=updated,
    )


def _format_error_md(heading: str, errors: Sequence[str]) -> str:
    lines = [f"### {heading}", "", "Please edit this issue to fix:"]
    for err in errors:
        lines.append(f"- {err}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate GitHub Issue Form and patch opportunities.csv.")
    parser.add_argument("--kind", choices=["submit", "report"], required=True)
    parser.add_argument("--body-file", type=Path, required=True)
    parser.add_argument("--issue-number", default="")
    parser.add_argument("--csv", type=Path, default=Path("data/opportunities.csv"))
    parser.add_argument("--overrides", type=Path, default=Path("data/geocode_overrides.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/geocode_cache.json"))
    parser.add_argument("--fetch-geocode", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report-path", type=Path, default=None)
    args = parser.parse_args(argv)

    body = args.body_file.read_text(encoding="utf-8")
    existing = schema.read_opportunities_csv(args.csv)
    if args.kind == "submit":
        geocoder = OfflineGeocoder(
            overrides_path=args.overrides,
            cache_path=args.cache,
            allow_network=args.fetch_geocode,
        )
        result = apply_submission_issue(body, existing, geocoder, issue_number=args.issue_number)
        if result.ok and not args.dry_run and args.fetch_geocode:
            geocoder.save_cache()
    else:
        result = apply_report_issue(body, existing, issue_number=args.issue_number)

    if args.report_path is not None:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(result.summary_md, encoding="utf-8")

    print(result.summary_md)
    if not result.ok:
        return 1
    if not args.dry_run:
        schema.write_opportunities_csv(args.csv, result.updated_rows, validate=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
