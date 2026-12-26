"""Unified pipeline CLI for migrating, scraping, merging, geocoding, and link checking.

Examples:
    python3 -m pipeline.run_pipeline --mode full --skip-links --dry-run
    python3 -m pipeline.run_pipeline --mode full --skip-links --skip-geocode --report-path report.md
    python3 -m pipeline.run_pipeline --mode links --limit 25 --dry-run
    python3 -m pipeline.run_pipeline --mode migrate
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Callable, Mapping, Sequence

from pipeline import link_checker, merge, migrate_legacy, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources import SourceAdapter, get_adapters


def run_full(
    *,
    csv_path: Path,
    curated_seeds_path: Path,
    overrides_path: Path,
    cache_path: Path,
    selected_sources: Sequence[str] | None = None,
    adapters: Mapping[str, SourceAdapter] | None = None,
    skip_geocode: bool = False,
    skip_links: bool = False,
    dry_run: bool = False,
    max_simplify: int = 60,
    reference_date: date | None = None,
    fetcher: Callable[[str], str] | None = None,
    link_requester: link_checker.RequesterFn | None = None,
) -> tuple[list[dict[str, str]], str]:
    """Run curated merge + all selected source adapters + optional link checks."""
    existing = schema.read_opportunities_csv(csv_path) if csv_path.exists() else []
    curated = schema.read_opportunities_csv(curated_seeds_path) if curated_seeds_path.exists() else []
    geocoder = OfflineGeocoder(
        overrides_path=overrides_path,
        cache_path=cache_path,
        allow_network=not skip_geocode,
    )

    merged, curated_report = merge.merge_opportunities(existing, curated)

    registry = dict(adapters) if adapters is not None else get_adapters(max_simplify=max_simplify)
    names = list(selected_sources) if selected_sources else list(registry.keys())
    unknown = [n for n in names if n not in registry]
    if unknown:
        raise ValueError(f"Unknown source adapter(s): {', '.join(unknown)}")

    report_sections = [
        "# stemcompass Pipeline Report",
        "",
        f"- **Date:** {(reference_date or date.today()).isoformat()}",
        f"- **Mode:** `full` ({'dry-run' if dry_run else 'write'})",
        f"- **Curated seeds merged:** {len(curated)} (+{len(curated_report.added)} added, {len(curated_report.updated)} updated)",
        "",
        "## Source Runs",
        "",
    ]

    all_scraped: list[dict[str, str]] = []
    for name in names:
        adapter = registry[name]
        result = adapter.fetch(geocoder, reference_date=reference_date, fetcher=fetcher)
        if result.error:
            report_sections.append(f"- `{name}`: **FAILED** — {result.error}")
            continue
        valid_rows: list[dict[str, str]] = []
        invalid_count = 0
        for row in result.rows:
            if not schema.validate_row(row):
                valid_rows.append(row)
            else:
                invalid_count += 1
        all_scraped.extend(valid_rows)
        extra = f" ({invalid_count} invalid dropped)" if invalid_count else ""
        report_sections.append(f"- `{name}`: fetched **{len(valid_rows)}** valid row(s){extra}")

    merged, scrape_report = merge.merge_opportunities(merged, all_scraped)
    report_sections.extend(["", scrape_report.to_markdown()])

    if not skip_links:
        merged, link_report = link_checker.apply_link_checks(
            merged,
            reference_date=reference_date,
            requester=link_requester,
        )
        report_sections.extend(["", link_report.to_markdown()])

    merged.sort(
        key=lambda r: (
            r["source"] != "curated_seed",
            r["region"].lower(),
            r["country"].lower(),
            r["title"].lower(),
        )
    )

    errors = schema.validate_dataset(merged)
    if errors:
        raise ValueError("Pipeline produced invalid dataset:\n- " + "\n- ".join(errors[:20]))

    report_sections.extend(
        [
            "",
            f"**Total rows:** {len(merged)}",
        ]
    )
    report_md = "\n".join(report_sections) + "\n"

    if not dry_run:
        if not skip_geocode:
            geocoder.save_cache()
        schema.write_opportunities_csv(csv_path, merged, validate=True)

    return merged, report_md


def run_links(
    *,
    csv_path: Path,
    limit: int | None = None,
    max_workers: int = 8,
    timeout: float = 10.0,
    dry_run: bool = False,
    reference_date: date | None = None,
    link_requester: link_checker.RequesterFn | None = None,
) -> tuple[list[dict[str, str]], str]:
    """Run polite link-health checks across opportunities CSV."""
    rows = schema.read_opportunities_csv(csv_path)
    updated, link_report = link_checker.apply_link_checks(
        rows,
        max_workers=max_workers,
        timeout=timeout,
        limit=limit,
        reference_date=reference_date,
        requester=link_requester,
    )
    report_md = (
        "# stemcompass Link Check Report\n\n"
        f"- **Date:** {(reference_date or date.today()).isoformat()}\n"
        f"- **Mode:** `links` ({'dry-run' if dry_run else 'write'})\n\n"
        + link_report.to_markdown()
        + "\n"
    )
    if not dry_run:
        schema.write_opportunities_csv(csv_path, updated, validate=True)
    return updated, report_md


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="stemcompass data pipeline runner.")
    parser.add_argument("--mode", choices=["full", "links", "migrate"], default="full")
    parser.add_argument("--sources", default="", help="Comma-separated adapter names (default: all).")
    parser.add_argument("--csv", type=Path, default=Path("data/opportunities.csv"))
    parser.add_argument("--curated-seeds", type=Path, default=Path("data/curated_seeds.csv"))
    parser.add_argument("--overrides", type=Path, default=Path("data/geocode_overrides.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/geocode_cache.json"))
    parser.add_argument("--skip-geocode", action="store_true")
    parser.add_argument("--skip-links", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="Limit link checks in --mode links.")
    parser.add_argument("--max-simplify", type=int, default=60)
    parser.add_argument("--report-path", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.mode == "migrate":
        stats = migrate_legacy.run_migration(
            curated_seeds_csv=args.curated_seeds,
            output_csv=args.csv,
            overrides_path=args.overrides,
            cache_path=args.cache,
            allow_network=not args.skip_geocode,
        )
        print(f"Migrated {stats.total_output} row(s) -> {args.csv}")
        return 0

    if args.mode == "links":
        _, report_md = run_links(
            csv_path=args.csv,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    else:
        selected = [s.strip() for s in args.sources.split(",") if s.strip()] or None
        _, report_md = run_full(
            csv_path=args.csv,
            curated_seeds_path=args.curated_seeds,
            overrides_path=args.overrides,
            cache_path=args.cache,
            selected_sources=selected,
            skip_geocode=args.skip_geocode,
            skip_links=args.skip_links,
            dry_run=args.dry_run,
            max_simplify=args.max_simplify,
        )

    print(report_md)
    if args.report_path is not None:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(report_md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
