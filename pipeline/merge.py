"""Merge & conflict resolution engine enforcing SCHEMA.md protection rules.

Rules:
- Rows with manual_override == "true" or source in CURATED_SOURCES are protected:
  automated scrapers never overwrite their content fields, only log proposed diffs
  and refresh checked http_status / last_verified when explicitly newer.
- Deduplication matches by exact id, then (title, institute), then url_match_key
  when titles/types refer to the same program.
- Existing IDs are preserved across updates so bookmarks and issue refs stay valid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from pipeline import schema

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({"the", "of", "for", "in", "and", "at", "to", "a", "an", "program", "programme"})

_METADATA_FIELDS = frozenset({"id", "source", "manual_override", "http_status", "last_verified"})
_MULTI_TENANT_HOST_SUFFIXES = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "workable.com",
    "icims.com",
    "scholars4dev.com",
    "opportunitiescircle.com",
    "sites.google.com",
    "github.com",
    "notion.site",
    "linkedin.com",
)
_VOLATILE_SCRAPER_FIELDS = frozenset(
    {
        "deadline_date",
        "deadline_cycle",
        "deadline_status",
        "application_start",
        "stipend",
        "funding_details",
        "timeline",
        "positions",
    }
)


def is_protected(row: Mapping[str, str]) -> bool:
    """Return True if automated scrapers must not overwrite content fields."""
    if (row.get("manual_override") or "").strip().lower() == "true":
        return True
    return (row.get("source") or "").strip() in schema.CURATED_SOURCES


def _norm_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _title_tokens(title: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(title.lower()) if t not in _STOPWORDS and len(t) > 1}


def _titles_look_same(a: str, b: str) -> bool:
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = _title_tokens(na), _title_tokens(nb)
    if not ta or not tb:
        return False
    overlap = len(ta & tb)
    union = len(ta | tb)
    return (overlap / union) >= 0.5


def _title_inst_key(row: Mapping[str, str]) -> tuple[str, str] | None:
    title = _norm_text(row.get("title"))
    inst = _norm_text(row.get("institute"))
    if title and inst:
        return (title, inst)
    return None


@dataclass
class ProposedChange:
    row_id: str
    title: str
    incoming_source: str
    diffs: dict[str, tuple[str, str]]  # field -> (existing, incoming)


@dataclass
class MergeReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    protected_skipped: list[str] = field(default_factory=list)
    unchanged: int = 0
    proposed_updates: list[ProposedChange] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "added_count": len(self.added),
            "updated_count": len(self.updated),
            "protected_skipped_count": len(self.protected_skipped),
            "unchanged_count": self.unchanged,
            "proposed_updates_count": len(self.proposed_updates),
            "added": list(self.added),
            "updated": list(self.updated),
            "protected_skipped": list(self.protected_skipped),
            "proposed_updates": [
                {
                    "id": p.row_id,
                    "title": p.title,
                    "incoming_source": p.incoming_source,
                    "diffs": {k: {"existing": v[0], "incoming": v[1]} for k, v in p.diffs.items()},
                }
                for p in self.proposed_updates
            ],
        }

    def to_markdown(self) -> str:
        lines = [
            "## Merge Summary",
            "",
            f"- **Added:** {len(self.added)}",
            f"- **Updated:** {len(self.updated)}",
            f"- **Protected (kept curated):** {len(self.protected_skipped)}",
            f"- **Proposed edits on protected rows:** {len(self.proposed_updates)}",
            f"- **Unchanged:** {self.unchanged}",
        ]
        if self.added:
            lines.extend(["", "### Added (sample up to 20)"])
            for item in self.added[:20]:
                lines.append(f"- {item}")
        if self.proposed_updates:
            lines.extend(["", "### Proposed Updates for Manual Review (sample up to 20)"])
            for prop in self.proposed_updates[:20]:
                fields = ", ".join(sorted(prop.diffs.keys()))
                lines.append(
                    f"- `{prop.row_id}` ({prop.title}) from `{prop.incoming_source}`: {fields}"
                )
        return "\n".join(lines)


def _find_match_index(
    incoming: Mapping[str, str],
    rows: Sequence[dict[str, str]],
    by_id: dict[str, int],
    by_title_inst: dict[tuple[str, str], int],
    by_url_key: dict[str, list[int]],
) -> int | None:
    inc_id = (incoming.get("id") or "").strip()
    if inc_id and inc_id in by_id:
        return by_id[inc_id]

    ti_key = _title_inst_key(incoming)
    if ti_key and ti_key in by_title_inst:
        return by_title_inst[ti_key]

    url_key = schema.url_match_key(incoming.get("url") or "")
    if url_key and url_key in by_url_key:
        candidates = by_url_key[url_key]
        for idx in candidates:
            existing = rows[idx]
            if _titles_look_same(existing["title"], incoming.get("title") or ""):
                return idx
        # If incoming shares a unique URL and the same type, still match conservatively
        # only when both aren't distinct named courses/programs on a portal page.
        if len(candidates) == 1:
            existing = rows[candidates[0]]
            inc_type = (incoming.get("type") or "").strip()
            if existing["type"] == inc_type and not (
                existing["source"] in schema.CURATED_SOURCES
                and (incoming.get("source") or "").strip() in schema.CURATED_SOURCES
            ):
                return candidates[0]

    # Secondary subpage/same-host dedup (e.g. ".../surf" vs ".../surf/application_information"),
    # skipping multi-tenant job boards and aggregator domains.
    if url_key:
        inc_host = url_key.split("/", 1)[0]
        if not any(inc_host == s or inc_host.endswith("." + s) for s in _MULTI_TENANT_HOST_SUFFIXES):
            inc_type = (incoming.get("type") or "").strip()
            inc_tokens = _title_tokens(incoming.get("title") or "")
            for ex_url_key, candidates in by_url_key.items():
                ex_host = ex_url_key.split("/", 1)[0]
                if ex_host != inc_host:
                    continue
                is_subpage = ex_url_key.startswith(url_key + "/") or url_key.startswith(ex_url_key + "/")
                for idx in candidates:
                    existing = rows[idx]
                    if existing["type"] != inc_type:
                        continue
                    ex_tokens = _title_tokens(existing["title"])
                    if is_subpage and (inc_tokens & ex_tokens):
                        return idx
                    if inc_tokens and ex_tokens:
                        jaccard = len(inc_tokens & ex_tokens) / len(inc_tokens | ex_tokens)
                        if jaccard >= 0.65:
                            return idx
    return None


def _should_update_status(existing: Mapping[str, str], incoming: Mapping[str, str]) -> bool:
    inc_status = (incoming.get("http_status") or "").strip()
    if not inc_status or inc_status == "unchecked":
        return False
    ex_date = (existing.get("last_verified") or "").strip()
    inc_date = (incoming.get("last_verified") or "").strip()
    if inc_date and ex_date and inc_date < ex_date:
        return False
    return (
        inc_status != (existing.get("http_status") or "").strip()
        or (inc_date and inc_date != ex_date)
    )


def _index_row(
    idx: int,
    row: Mapping[str, str],
    by_id: dict[str, int],
    by_title_inst: dict[tuple[str, str], int],
    by_url_key: dict[str, list[int]],
) -> None:
    if row["id"]:
        by_id[row["id"]] = idx
    ti_key = _title_inst_key(row)
    if ti_key and ti_key not in by_title_inst:
        by_title_inst[ti_key] = idx
    url_key = schema.url_match_key(row["url"])
    if url_key:
        by_url_key.setdefault(url_key, []).append(idx)


def merge_opportunities(
    existing_rows: Sequence[Mapping[str, str]],
    incoming_rows: Sequence[Mapping[str, str]],
) -> tuple[list[dict[str, str]], MergeReport]:
    """Merge incoming records into existing canonical rows per SCHEMA.md rules."""
    merged: list[dict[str, str]] = [
        {col: (row.get(col) or "").strip() for col in schema.COLUMNS} for row in existing_rows
    ]
    report = MergeReport()

    by_id: dict[str, int] = {}
    by_title_inst: dict[tuple[str, str], int] = {}
    by_url_key: dict[str, list[int]] = {}
    for idx, row in enumerate(merged):
        _index_row(idx, row, by_id, by_title_inst, by_url_key)

    for raw_inc in incoming_rows:
        inc = {col: (raw_inc.get(col) or "").strip() for col in schema.COLUMNS}
        if not inc["id"]:
            inc["id"] = schema.generate_id(inc["title"], inc["url"], inc["institute"])
        if not inc["manual_override"]:
            inc["manual_override"] = "false"
        if not inc["http_status"]:
            inc["http_status"] = "unchecked"

        match_idx = _find_match_index(inc, merged, by_id, by_title_inst, by_url_key)
        if match_idx is None:
            new_idx = len(merged)
            merged.append(inc)
            _index_row(new_idx, inc, by_id, by_title_inst, by_url_key)
            report.added.append(f"{inc['id']} ({inc['title']})")
            continue

        ex = merged[match_idx]
        inc_is_curated = inc["source"] in schema.CURATED_SOURCES
        changed = False

        if is_protected(ex) and not inc_is_curated:
            # Never overwrite curated/manual content fields from automated scrapers.
            diffs: dict[str, tuple[str, str]] = {}
            for col in schema.COLUMNS:
                if col in _METADATA_FIELDS or col == "notes":
                    continue
                if inc[col] and inc[col] != ex[col]:
                    diffs[col] = (ex[col], inc[col])
            if diffs:
                report.proposed_updates.append(
                    ProposedChange(
                        row_id=ex["id"],
                        title=ex["title"],
                        incoming_source=inc["source"],
                        diffs=diffs,
                    )
                )
            if _should_update_status(ex, inc):
                ex["http_status"] = inc["http_status"]
                if inc["last_verified"]:
                    ex["last_verified"] = inc["last_verified"]
                changed = True
            if changed:
                report.updated.append(f"{ex['id']} (status refresh)")
            else:
                report.protected_skipped.append(f"{ex['id']} ({ex['title']})")
            continue

        if inc_is_curated:
            # Curated source update wins on non-empty fields; preserve existing ID.
            for col in schema.COLUMNS:
                if col == "id":
                    continue
                if col == "manual_override":
                    new_val = "true" if (ex[col] == "true" or inc[col] == "true") else "false"
                    if new_val != ex[col]:
                        ex[col] = new_val
                        changed = True
                    continue
                if col in {"http_status", "last_verified"}:
                    continue
                if inc[col] and inc[col] != ex[col]:
                    ex[col] = inc[col]
                    changed = True
            if _should_update_status(ex, inc):
                ex["http_status"] = inc["http_status"]
                if inc["last_verified"]:
                    ex["last_verified"] = inc["last_verified"]
                changed = True
        else:
            # Non-protected scraper row merged with another scraper row.
            for col in schema.COLUMNS:
                if col in _METADATA_FIELDS:
                    continue
                if not ex[col] and inc[col]:
                    ex[col] = inc[col]
                    changed = True
                elif col in _VOLATILE_SCRAPER_FIELDS and inc[col] and inc[col] != ex[col]:
                    ex[col] = inc[col]
                    changed = True
            if _should_update_status(ex, inc):
                ex["http_status"] = inc["http_status"]
                if inc["last_verified"]:
                    ex["last_verified"] = inc["last_verified"]
                changed = True

        # Re-index in case title/institute/url changed during curated update.
        _index_row(match_idx, ex, by_id, by_title_inst, by_url_key)
        if changed:
            report.updated.append(f"{ex['id']} ({ex['title']})")
        else:
            report.unchanged += 1

    return merged, report
