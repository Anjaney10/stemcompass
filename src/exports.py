"""CSV export, RFC 5545 .ics calendar export, and GitHub Issue Form URL builders."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping, Sequence
from urllib.parse import urlencode

from pipeline import schema
from src.data_loader import DEFAULT_REPO_SLUG


def records_to_csv_bytes(records: Sequence[Mapping[str, Any]]) -> bytes:
    """Serialize records to UTF-8 CSV using exact canonical schema columns."""
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=list(schema.COLUMNS),
        lineterminator="\n",
        extrasaction="ignore",
    )
    writer.writeheader()
    for rec in records:
        writer.writerow({col: str(rec.get(col) or "") for col in schema.COLUMNS})
    return buf.getvalue().encode("utf-8")


def escape_ics_text(text: str | None) -> str:
    """Escape text values per RFC 5545 section 3.3.11."""
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\\", "\\\\")
    cleaned = cleaned.replace(";", r"\;")
    cleaned = cleaned.replace(",", r"\,")
    cleaned = cleaned.replace("\n", r"\n")
    return cleaned


def records_to_ics_bytes(
    records: Sequence[Mapping[str, Any]],
    *,
    calendar_name: str = "STEMCompass Deadlines",
    now_utc: datetime | None = None,
) -> bytes:
    """Build an RFC 5545 .ics calendar containing all-day events for exact deadlines."""
    stamp = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//STEMCompass//Opportunities Hub//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_ics_text(calendar_name)}",
    ]

    for rec in records:
        dl_raw = str(rec.get("deadline_date") or "").strip()
        if not dl_raw or not schema.is_valid_iso_date(dl_raw):
            continue
        dl_date = date.fromisoformat(dl_raw)
        next_day = dl_date + timedelta(days=1)
        opp_id = str(rec.get("id") or schema.generate_id(str(rec.get("title") or "opp"), str(rec.get("url") or "")))
        title = str(rec.get("title") or "STEM Opportunity")
        institute = str(rec.get("institute") or "")
        summary = f"Deadline: {title}"
        desc_parts = [
            f"Type: {rec.get('type') or ''}",
            f"Institute: {institute}" if institute else "",
            f"Funding: {rec.get('stipend') or rec.get('funding_details') or 'See site'}",
            f"Link: {rec.get('url') or ''}",
        ]
        description = "\n".join(part for part in desc_parts if part)
        loc = ", ".join(p for p in (str(rec.get("city") or ""), str(rec.get("country") or "")) if p)

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{opp_id}@stemcompass",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{dl_date.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{next_day.strftime('%Y%m%d')}",
                f"SUMMARY:{escape_ics_text(summary)}",
                f"DESCRIPTION:{escape_ics_text(description)}",
            ]
        )
        if loc:
            lines.append(f"LOCATION:{escape_ics_text(loc)}")
        url = str(rec.get("url") or "").strip()
        if url:
            lines.append(f"URL:{url}")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def build_submit_issue_url(repo_slug: str = DEFAULT_REPO_SLUG) -> str:
    """Return URL linking directly to the Submit Opportunity GitHub Issue Form."""
    params = urlencode({"template": "submit_opportunity.yml"})
    return f"https://github.com/{repo_slug}/issues/new?{params}"


def build_report_issue_url(
    record: Mapping[str, Any],
    repo_slug: str = DEFAULT_REPO_SLUG,
) -> str:
    """Return pre-filled URL linking to the Report Outdated Info GitHub Issue Form."""
    opp_id = str(record.get("id") or "")
    title = str(record.get("title") or "")
    params = urlencode(
        {
            "template": "report_outdated.yml",
            "title": f"[Outdated] {title[:70]}",
            "opp_id": opp_id,
            "opp_title": title,
            "evidence_url": str(record.get("url") or ""),
        }
    )
    return f"https://github.com/{repo_slug}/issues/new?{params}"
