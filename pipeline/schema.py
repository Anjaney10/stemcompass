"""Canonical CSV schema, ID generation, URL normalization, and validation.

Uses only the Python standard library so it runs anywhere (local Termux,
Codespaces, GitHub Actions) without heavy third-party dependencies.
"""

from __future__ import annotations

import csv
import hashlib
import re
import sys
from datetime import date
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MULTI_VALUE_SEP = "|"

COLUMNS: tuple[str, ...] = (
    "id",
    "title",
    "institute",
    "type",
    "degree_levels",
    "subjects",
    "sub_discipline",
    "scope",
    "mode",
    "country",
    "region",
    "city",
    "latitude",
    "longitude",
    "location_precision",
    "deadline_date",
    "deadline_cycle",
    "deadline_status",
    "timeline",
    "application_start",
    "stipend",
    "funding_details",
    "eligibility",
    "prof_acceptance_required",
    "sop_required",
    "lor_required",
    "cgpa_cutoff",
    "positions",
    "description",
    "url",
    "source",
    "manual_override",
    "http_status",
    "last_verified",
    "notes",
)

REQUIRED_FIELDS: tuple[str, ...] = (
    "id",
    "title",
    "type",
    "url",
    "source",
    "manual_override",
)

TYPES: frozenset[str] = frozenset(
    {
        "Internship",
        "PhD Scholarship",
        "Fellowship",
        "Scholarship",
        "Training/School",
        "Research Program",
        "Postdoc",
        "Course",
    }
)

DEGREE_LEVELS: frozenset[str] = frozenset(
    {
        "Undergrad",
        "Master's",
        "PhD",
        "Postdoc",
        "High School",
        "Any",
    }
)

SUBJECTS: frozenset[str] = frozenset(
    {
        "Biology",
        "Chemistry",
        "Physics",
        "Mathematics",
        "Computer Science",
        "AI/ML",
        "Engineering",
        "Electrical/ECE",
        "Earth/Space",
        "Materials",
        "Biomedical",
        "Interdisciplinary",
        "Other",
    }
)

SCOPES: frozenset[str] = frozenset({"National", "International", "Global"})
MODES: frozenset[str] = frozenset({"Onsite", "Online", "Hybrid"})

REGIONS: frozenset[str] = frozenset(
    {
        "North America",
        "Europe",
        "Asia",
        "Oceania",
        "South America",
        "Africa",
        "Middle East",
        "Global",
        "Multiple",
    }
)

LOCATION_PRECISIONS: frozenset[str] = frozenset(
    {"institute", "city", "country", "global", "unknown"}
)

DEADLINE_STATUSES: frozenset[str] = frozenset(
    {"open", "upcoming", "closed", "rolling", "recurring_estimate", "unknown"}
)

TRISTATE_VALUES: frozenset[str] = frozenset({"yes", "no", "varies", "unknown"})
BOOL_VALUES: frozenset[str] = frozenset({"true", "false"})

HTTP_STATUSES: frozenset[str] = frozenset(
    {
        "unchecked",
        "ok",
        "redirect",
        "broken_404",
        "broken_other",
        "blocked_or_gated",
        "network_error",
    }
)

CURATED_SOURCES: frozenset[str] = frozenset(
    {"curated_seed", "legacy_notion", "community_issue", "manual"}
)

_SINGLE_ENUM_RULES: dict[str, frozenset[str]] = {
    "type": TYPES,
    "scope": SCOPES,
    "mode": MODES,
    "region": REGIONS,
    "location_precision": LOCATION_PRECISIONS,
    "deadline_status": DEADLINE_STATUSES,
    "prof_acceptance_required": TRISTATE_VALUES,
    "sop_required": TRISTATE_VALUES,
    "lor_required": TRISTATE_VALUES,
    "manual_override": BOOL_VALUES,
    "http_status": HTTP_STATUSES,
}

_MULTI_ENUM_RULES: dict[str, frozenset[str]] = {
    "degree_levels": DEGREE_LEVELS,
    "subjects": SUBJECTS,
}

_DATE_FIELDS: tuple[str, ...] = ("deadline_date", "last_verified")

_TRACKING_PARAMS: frozenset[str] = frozenset(
    {
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "igshid",
        "mkt_tok",
    }
)

_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*-[0-9a-f]{8}$")
_ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _clean_text(value: str | None) -> str:
    return (value or "").strip()


def _slugify(text: str, max_length: int = 40) -> str:
    slug = _SLUG_NON_ALNUM.sub("-", text.lower()).strip("-")
    if not slug:
        return "opp"
    if len(slug) <= max_length:
        return slug
    trimmed = slug[:max_length].rstrip("-")
    return trimmed or slug[:max_length]


def normalize_url(url: str) -> str:
    """Return a cleaned URL preserving scheme while stripping tracking noise."""
    raw = _clean_text(url)
    if not raw:
        return ""

    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.netloc:
        return raw

    host = (parts.hostname or "").lower()
    if not host:
        return raw

    port = parts.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"{host}:{port}" if port else host

    path = re.sub(r"/{2,}", "/", parts.path or "")
    if path.endswith("/") and path != "/":
        path = path.rstrip("/")
    elif path == "/":
        path = ""

    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    query_pairs.sort()
    query = urlencode(query_pairs)

    return urlunsplit((scheme, netloc, path, query, ""))


def url_match_key(url: str) -> str:
    """Return a scheme-agnostic, www-stripped canonical key for deduplication."""
    cleaned = normalize_url(url)
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return cleaned.lower()
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return urlunsplit(("", netloc, parts.path, parts.query, "")).lstrip("/")


def is_valid_url(url: str) -> bool:
    """Validate that a string is a well-formed http(s) URL with a host."""
    raw = _clean_text(url)
    if not raw or any(ch.isspace() for ch in raw):
        return False
    try:
        parts = urlsplit(raw)
        port = parts.port  # raises ValueError on bad port
    except ValueError:
        return False
    if parts.scheme.lower() not in {"http", "https"}:
        return False
    host = parts.hostname or ""
    if not host or ("." not in host and host != "localhost"):
        return False
    if port is not None and not (1 <= port <= 65535):
        return False
    return True


def is_valid_iso_date(value: str) -> bool:
    """Validate YYYY-MM-DD calendar date format."""
    raw = _clean_text(value)
    if not _ISO_DATE_PATTERN.match(raw):
        return False
    try:
        date.fromisoformat(raw)
    except ValueError:
        return False
    return True


def parse_multi_value(value: str | None) -> list[str]:
    """Split a pipe-delimited string into deduplicated non-empty tokens."""
    if not value:
        return []
    seen: set[str] = set()
    items: list[str] = []
    for part in value.split(MULTI_VALUE_SEP):
        token = part.strip()
        if token and token not in seen:
            seen.add(token)
            items.append(token)
    return items


def format_multi_value(values: Iterable[str]) -> str:
    """Join non-empty tokens with '|' while preserving first-seen order."""
    seen: set[str] = set()
    items: list[str] = []
    for value in values:
        token = _clean_text(value)
        if token and token not in seen:
            seen.add(token)
            items.append(token)
    return MULTI_VALUE_SEP.join(items)


def generate_id(title: str, url: str = "", institute: str = "") -> str:
    """Generate a deterministic, human-readable unique opportunity ID."""
    clean_title = _clean_text(title)
    title_norm = re.sub(r"\s+", " ", clean_title.lower())
    key = url_match_key(url)
    if not key:
        key = re.sub(r"\s+", " ", _clean_text(institute).lower())
    digest = hashlib.sha1(f"{key}|{title_norm}".encode("utf-8")).hexdigest()[:8]
    return f"{_slugify(clean_title)}-{digest}"


def empty_row() -> dict[str, str]:
    """Return a blank row dict containing every canonical column."""
    row = {col: "" for col in COLUMNS}
    row["manual_override"] = "false"
    row["http_status"] = "unchecked"
    return row


def validate_row(row: Mapping[str, str], row_index: int | None = None) -> list[str]:
    """Validate a single row dict against the schema and return error strings."""
    prefix = f"row {row_index}: " if row_index is not None else ""
    errors: list[str] = []

    unknown_keys = sorted(set(row.keys()) - set(COLUMNS))
    if unknown_keys:
        errors.append(f"{prefix}unexpected column(s): {', '.join(unknown_keys)}")

    missing_keys = [col for col in COLUMNS if col not in row]
    if missing_keys:
        errors.append(f"{prefix}missing column(s): {', '.join(missing_keys)}")

    for field in REQUIRED_FIELDS:
        if not _clean_text(row.get(field)):
            errors.append(f"{prefix}required field '{field}' is empty")

    row_id = _clean_text(row.get("id"))
    if row_id and not _ID_PATTERN.match(row_id):
        errors.append(
            f"{prefix}invalid id '{row_id}' (expected lowercase slug + '-<8 hex>')"
        )

    url = _clean_text(row.get("url"))
    if url and not is_valid_url(url):
        errors.append(f"{prefix}invalid url '{url}'")

    for field, allowed in _SINGLE_ENUM_RULES.items():
        val = _clean_text(row.get(field))
        if val and val not in allowed:
            errors.append(
                f"{prefix}invalid value '{val}' for '{field}'; "
                f"allowed: {', '.join(sorted(allowed))}"
            )

    for field, allowed in _MULTI_ENUM_RULES.items():
        val = _clean_text(row.get(field))
        if not val:
            continue
        if any(not part.strip() for part in val.split(MULTI_VALUE_SEP)):
            errors.append(f"{prefix}empty token in multi-value field '{field}': '{val}'")
        tokens = parse_multi_value(val)
        raw_tokens = [part.strip() for part in val.split(MULTI_VALUE_SEP) if part.strip()]
        if len(tokens) != len(raw_tokens):
            errors.append(f"{prefix}duplicate token(s) in '{field}': '{val}'")
        bad = [tok for tok in tokens if tok not in allowed]
        if bad:
            errors.append(
                f"{prefix}invalid token(s) {bad} for '{field}'; "
                f"allowed: {', '.join(sorted(allowed))}"
            )

    for field in _DATE_FIELDS:
        val = _clean_text(row.get(field))
        if val and not is_valid_iso_date(val):
            errors.append(
                f"{prefix}invalid ISO date '{val}' for '{field}' (expected YYYY-MM-DD)"
            )

    lat_raw = _clean_text(row.get("latitude"))
    lon_raw = _clean_text(row.get("longitude"))
    if bool(lat_raw) != bool(lon_raw):
        errors.append(
            f"{prefix}latitude and longitude must both be provided or both be empty"
        )
    elif lat_raw and lon_raw:
        try:
            lat = float(lat_raw)
            if not (-90.0 <= lat <= 90.0):
                errors.append(f"{prefix}latitude {lat} out of range [-90, 90]")
        except ValueError:
            errors.append(f"{prefix}invalid latitude '{lat_raw}'")
        try:
            lon = float(lon_raw)
            if not (-180.0 <= lon <= 180.0):
                errors.append(f"{prefix}longitude {lon} out of range [-180, 180]")
        except ValueError:
            errors.append(f"{prefix}invalid longitude '{lon_raw}'")

    return errors


def validate_dataset(rows: Sequence[Mapping[str, str]]) -> list[str]:
    """Validate every row plus dataset-level uniqueness constraints."""
    errors: list[str] = []
    seen_ids: dict[str, int] = {}

    for idx, row in enumerate(rows, start=1):
        errors.extend(validate_row(row, row_index=idx))
        row_id = _clean_text(row.get("id"))
        if row_id:
            if row_id in seen_ids:
                errors.append(
                    f"row {idx}: duplicate id '{row_id}' (first seen at row {seen_ids[row_id]})"
                )
            else:
                seen_ids[row_id] = idx

    return errors


def read_opportunities_csv(path: str | Path) -> list[dict[str, str]]:
    """Read a canonical opportunities CSV file into normalized row dicts."""
    csv_path = Path(path)
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{csv_path}: CSV file has no header row")
        if tuple(reader.fieldnames) != COLUMNS:
            raise ValueError(
                f"{csv_path}: header mismatch.\n"
                f"Expected: {list(COLUMNS)}\n"
                f"Actual:   {list(reader.fieldnames)}"
            )
        rows: list[dict[str, str]] = []
        for raw_row in reader:
            if None in raw_row:
                raise ValueError(
                    f"{csv_path}: row {reader.line_num} has more fields than header columns"
                )
            rows.append({col: (raw_row.get(col) or "") for col in COLUMNS})
        return rows


def write_opportunities_csv(
    path: str | Path,
    rows: Sequence[Mapping[str, str]],
    *,
    validate: bool = True,
) -> None:
    """Write canonical opportunities CSV with exact column order and LF endings."""
    normalized_rows = [{col: _clean_text(row.get(col)) for col in COLUMNS} for row in rows]
    if validate:
        errors = validate_dataset(normalized_rows)
        if errors:
            raise ValueError(
                "Refusing to write invalid opportunities dataset:\n- "
                + "\n- ".join(errors[:25])
            )

    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(COLUMNS),
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(normalized_rows)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to validate an opportunities CSV file."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("Usage: python3 -m pipeline.schema <path/to/opportunities.csv>", file=sys.stderr)
        return 2
    target = Path(args[0])
    try:
        rows = read_opportunities_csv(target)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    errors = validate_dataset(rows)
    if errors:
        print(f"INVALID ({len(errors)} error(s)) in {target}:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"VALID: {len(rows)} row(s) in {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
