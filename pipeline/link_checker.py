"""Polite HTTP link health checker classifying URLs into canonical http_status values.

Distinguishes real dead links (404/410) from bot-protected or rate-limited sites
(401/403/429/451) so university/government pages aren't falsely marked broken.

Usage:
    python3 -m pipeline.link_checker --csv data/opportunities.csv --dry-run --limit 10
"""

from __future__ import annotations

import argparse
import concurrent.futures
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Mapping, Sequence

from pipeline import schema

DEFAULT_USER_AGENT = "stemcompass-linkcheck/1.0 (+https://github.com/Anjaney10/stemcompass)"
_HEAD_FALLBACK_CODES = frozenset({400, 403, 405, 501})
_BLOCKED_CODES = frozenset({401, 403, 429, 451})


@dataclass(frozen=True)
class LinkCheckResult:
    url: str
    status: str  # canonical schema.HTTP_STATUSES value
    http_code: int | None = None
    final_url: str = ""
    detail: str = ""


@dataclass(frozen=True)
class LinkCheckReport:
    checked: int
    changed: int
    counts: dict[str, int]
    broken_ids: list[str]
    blocked_ids: list[str]

    def to_markdown(self) -> str:
        lines = [
            "## Link Health Summary",
            "",
            f"- **Checked:** {self.checked}",
            f"- **Status changes:** {self.changed}",
        ]
        for status, count in sorted(self.counts.items()):
            lines.append(f"- `{status}`: {count}")
        if self.broken_ids:
            lines.extend(["", "### Broken Links (404/410)"])
            for item in self.broken_ids[:30]:
                lines.append(f"- {item}")
        if self.blocked_ids:
            lines.extend(["", "### Blocked / Gated (401/403/429 — verify manually)"])
            for item in self.blocked_ids[:20]:
                lines.append(f"- {item}")
        return "\n".join(lines)


def classify_response(
    original_url: str,
    http_code: int | None,
    final_url: str = "",
    error: str = "",
) -> str:
    """Classify an HTTP probe outcome into a canonical schema.HTTP_STATUSES value."""
    if http_code is None:
        return "network_error"
    if 200 <= http_code < 300:
        if final_url:
            orig_key = schema.url_match_key(original_url)
            final_key = schema.url_match_key(final_url)
            if orig_key and final_key and orig_key != final_key:
                return "redirect"
        return "ok"
    if 300 <= http_code < 400:
        return "redirect"
    if http_code in {404, 410}:
        return "broken_404"
    if http_code in _BLOCKED_CODES:
        return "blocked_or_gated"
    _ = error
    return "broken_other"


def _urllib_probe(url: str, method: str, timeout: float, user_agent: str) -> tuple[int | None, str, str]:
    headers = {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    if method == "GET":
        headers["Range"] = "bytes=0-1024"
    req = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.getcode()), str(resp.geturl() or url), ""
    except urllib.error.HTTPError as exc:
        return int(exc.code), str(exc.geturl() or url), str(exc.reason or "")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return None, "", str(exc)


RequesterFn = Callable[[str, str], tuple[int | None, str, str]]


def check_url(
    url: str,
    *,
    timeout: float = 10.0,
    user_agent: str = DEFAULT_USER_AGENT,
    requester: RequesterFn | None = None,
) -> LinkCheckResult:
    """Check one URL using HEAD with polite GET fallback."""
    if not schema.is_valid_url(url):
        return LinkCheckResult(url=url, status="broken_other", detail="invalid URL")

    probe = requester or (lambda u, m: _urllib_probe(u, m, timeout, user_agent))
    code, final_url, err = probe(url, "HEAD")
    if code in _HEAD_FALLBACK_CODES or code is None:
        get_code, get_final, get_err = probe(url, "GET")
        if get_code is not None or code is None:
            code, final_url, err = get_code, get_final, get_err

    status = classify_response(url, code, final_url=final_url, error=err)
    return LinkCheckResult(
        url=url,
        status=status,
        http_code=code,
        final_url=final_url,
        detail=err,
    )


def apply_link_checks(
    rows: Sequence[Mapping[str, str]],
    *,
    max_workers: int = 8,
    timeout: float = 10.0,
    limit: int | None = None,
    reference_date: date | None = None,
    requester: RequesterFn | None = None,
) -> tuple[list[dict[str, str]], LinkCheckReport]:
    """Check row URLs concurrently and update only http_status and last_verified."""
    updated = [{col: (r.get(col) or "").strip() for col in schema.COLUMNS} for r in rows]
    targets = updated if limit is None else updated[: max(0, limit)]
    unique_urls = sorted({r["url"] for r in targets if r["url"]})
    today_iso = (reference_date or date.today()).isoformat()

    results: dict[str, LinkCheckResult] = {}
    if unique_urls:
        workers = max(1, min(max_workers, len(unique_urls)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {
                pool.submit(check_url, url, timeout=timeout, requester=requester): url
                for url in unique_urls
            }
            for fut in concurrent.futures.as_completed(future_map):
                url = future_map[fut]
                results[url] = fut.result()

    counts: dict[str, int] = {}
    broken_ids: list[str] = []
    blocked_ids: list[str] = []
    changed = 0

    for row in targets:
        res = results.get(row["url"])
        if res is None:
            continue
        counts[res.status] = counts.get(res.status, 0) + 1
        if row["http_status"] != res.status or row["last_verified"] != today_iso:
            row["http_status"] = res.status
            row["last_verified"] = today_iso
            changed += 1
        if res.status == "broken_404":
            broken_ids.append(f"{row['id']} ({row['title']}) — {row['url']}")
        elif res.status == "blocked_or_gated":
            blocked_ids.append(f"{row['id']} ({row['title']}) — {row['url']}")

    report = LinkCheckReport(
        checked=len(targets),
        changed=changed,
        counts=counts,
        broken_ids=sorted(broken_ids),
        blocked_ids=sorted(blocked_ids),
    )
    return updated, report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check HTTP health of opportunity URLs.")
    parser.add_argument("--csv", type=Path, default=Path("data/opportunities.csv"))
    parser.add_argument("--output", type=Path, default=None, help="Output CSV path (defaults to --csv).")
    parser.add_argument("--max-workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    rows = schema.read_opportunities_csv(args.csv)
    updated, report = apply_link_checks(
        rows,
        max_workers=args.max_workers,
        timeout=args.timeout,
        limit=args.limit,
    )
    print(report.to_markdown())
    if not args.dry_run:
        schema.write_opportunities_csv(args.output or args.csv, updated, validate=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
