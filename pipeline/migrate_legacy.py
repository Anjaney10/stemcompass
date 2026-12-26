"""Migrate legacy_notion_2022.csv + original app.py curated programs to canonical CSVs.

Usage:
    python3 -m pipeline.migrate_legacy
    python3 -m pipeline.migrate_legacy --fetch-geocode
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Sequence

from pipeline import normalize, schema
from pipeline.geocoder import OfflineGeocoder

LEGACY_CSV_DEFAULT = Path("data/sources/legacy_notion_2022.csv")
CURATED_SEEDS_DEFAULT = Path("data/curated_seeds.csv")
OUTPUT_CSV_DEFAULT = Path("data/opportunities.csv")
OVERRIDES_DEFAULT = Path("data/geocode_overrides.json")
CACHE_DEFAULT = Path("data/geocode_cache.json")

# Ordered substring rules mapping messy legacy institute/title text or URL hosts
# to canonical keys in data/geocode_overrides.json (or multi-country markers).
_DOMAIN_TO_GEO_KEY: tuple[tuple[str, str], ...] = (
    ("weizmann.ac.il", "weizmann institute of science"),
    ("barc.gov.in", "barc mumbai"),
    ("ist.ac.at", "ist austria"),
    ("sserd.org", "sserd"),
    ("gipediinterns", "iit delhi"),
    ("iitb.ac.in", "iit bombay"),
    ("iitk.ac.in", "iit kanpur"),
    ("iitgn.ac.in", "iit gandhinagar"),
    ("iitr.ac.in", "iit roorkee"),
    ("isical.ac.in", "isi kolkata"),
    ("icts.res.in", "icts tifr"),
    ("hbcse.tifr.res.in", "hbcse tifr"),
    ("tifr.res.in", "tifr mumbai"),
    ("jncasr.ac.in", "jncasr"),
    ("stsci.edu", "space telescope science institute"),
    ("cuhk.edu.hk", "chinese university of hong kong"),
    ("ofi.si.edu", "smithsonian institution"),
    ("aalto.fi", "aalto science institute"),
    ("cnio.es", "cnio madrid"),
    ("itri.org.tw", "itri taiwan"),
    ("campusfrance.org", "campus france charpak"),
    ("saha.ac.in", "saha institute of nuclear physics"),
    ("niperahm.ac.in", "niper ahmedabad"),
    ("caltech.edu", "caltech"),
    ("iicb.res.in", "iicb csir"),
    ("daad.de", "daad germany"),
    ("iiserbpr.ac.in", "iiser berhampur"),
    ("u-tokyo.ac.jp", "university of tokyo kashiwa"),
    ("ntu.edu.sg", "ntu singapore"),
    ("desy.de", "desy hamburg"),
    ("oist.jp", "oist"),
    ("nig.ac.jp", "nigintern"),
    ("hsci.harvard.edu", "harvard stem cell institute"),
    ("ucsd.edu", "uc san diego"),
    ("studyintaiwan.org", "teep taiwan"),
    ("iiserpune.ac.in", "iiser pune"),
    ("iisermohali.ac.in", "iiser mohali"),
    ("iiserkol.ac.in", "iiser kolkata"),
    ("iisertvm.ac.in", "iiser thiruvananthapuram"),
    ("iitj.ac.in", "iit jodhpur"),
    ("iitrpr.ac.in", "iit ropar"),
    ("uohyd.ac.in", "university of hyderabad"),
    ("ncl-india.org", "ncl pune"),
    ("ncl.res.in", "ncl pune"),
    ("cbs.ac.in", "cebs mumbai"),
    ("iirs.gov.in", "iirs dehradun"),
    ("bsip.res.in", "birbal sahni institute of palaeosciences"),
    ("iist.ac.in", "iist thiruvananthapuram"),
    ("imsc.res.in", "imsc chennai"),
    ("iitg.ac.in", "iit guwahati"),
    ("prl.res.in", "prl ahmedabad"),
    ("rri.res.in", "raman research institute"),
    ("iucaa.in", "iucaa pune"),
    ("nitrkl.ac.in", "nit rourkela"),
    ("cmi.ac.in", "chennai mathematical institute"),
    ("uzh.ch", "university of zurich"),
    ("cshl.edu", "cold spring harbor laboratory"),
    ("sloankettering.edu", "gerstner sloan kettering"),
    ("imprs-ls.opencampus.net", "max planck institute of neurobiology"),
    ("ict.usc.edu", "usc ict"),
    ("eecs.berkeley.edu", "uc berkeley eecs"),
    ("mpia.de", "max planck institute for astronomy"),
    ("kaust.edu.sa", "kaust"),
    ("nus.edu.sg", "nus singapore"),
    ("janelia.org", "janelia research campus"),
    ("jic.ac.uk", "john innes centre"),
    ("lunenfeld.ca", "lunenfeld-tanenbaum research institute"),
    ("rockefeller.edu", "rockefeller university"),
    ("epfl.ch", "epfl"),
    ("bose.res.in", "snbncbs"),
    ("asu.edu", "arizona state university"),
    ("hkust", "hkust"),
    ("pg.ust.hk", "hkust"),
    ("rwth-aachen.de", "rwth aachen"),
    ("santafe.edu", "santa fe institute"),
    ("ipam.ucla.edu", "ucla ipam"),
    ("unisa.edu.au", "university of south australia"),
    ("cdri.res.in", "cdri lucknow"),
    ("hri.res.in", "hri prayagraj"),
    ("aries.res.in", "aries nainital"),
    ("ibab.ac.in", "ibab bangalore"),
    ("icsccb.org", "icsccb pune"),
    ("mitacs.ca", "mitacs globalink"),
    ("swissnex.org", "thinkswiss"),
    ("unipune.ac.in", "university of pune"),
)

_MULTI_COUNTRY_DOMAINS: tuple[tuple[str, str, str], ...] = (
    ("amgenscholars.com", "Multiple", "Asia"),
    ("shastriinstitute.org", "Multiple", "Multiple"),
    ("fulbrightprogram.org", "Multiple", "Global"),
    ("research.google", "Global", "Global"),
)

# Clean institute display names for garbled legacy entries.
_CLEAN_INSTITUTES: dict[str, str] = {
    "weizmann institute of science": "Weizmann Institute of Science",
    "sserd": "SSERD (Society for Space Education and R&D)",
    "iist thiruvananthapuram": "IIST Thiruvananthapuram",
    "nus singapore": "National University of Singapore (NUS)",
    "mitacs globalink": "Mitacs / Canadian Universities",
    "snbncbs": "S. N. Bose National Centre for Basic Sciences",
}


@dataclass(frozen=True)
class MigrationStats:
    raw_rows: int
    migrated_legacy: int
    skipped_invalid_url: list[str]
    merged_duplicates: list[str]
    curated_seeds: int
    total_output: int
    geocoded_count: int
    global_count: int
    missing_location_count: int


def _resolve_geo_key(url: str, institute: str) -> str:
    url_l = url.lower()
    for token, geo_key in _DOMAIN_TO_GEO_KEY:
        if token in url_l:
            return geo_key
    return normalize.clean_whitespace(institute).lower()


def _apply_location(row: dict[str, str], geocoder: OfflineGeocoder, url: str) -> None:
    url_l = url.lower()
    for token, country, region in _MULTI_COUNTRY_DOMAINS:
        if token in url_l:
            row["country"] = country
            row["region"] = region
            row["city"] = ""
            row["latitude"] = ""
            row["longitude"] = ""
            row["location_precision"] = "global"
            return

    geo_key = _resolve_geo_key(url, row["institute"])
    result = geocoder.lookup(geo_key)
    if result is None and row["institute"] and row["institute"] != "-":
        result = geocoder.lookup(row["institute"])

    if result is not None:
        row["latitude"] = f"{result.lat:.4f}"
        row["longitude"] = f"{result.lon:.4f}"
        row["location_precision"] = result.precision
        if result.city and not row["city"]:
            row["city"] = result.city
        if result.country and not row["country"]:
            row["country"] = result.country
        if result.region and not row["region"]:
            row["region"] = result.region
        elif row["country"] and not row["region"]:
            row["region"] = normalize.normalize_region(row["country"])
        if geo_key in _CLEAN_INSTITUTES:
            row["institute"] = _CLEAN_INSTITUTES[geo_key]
    else:
        row["location_precision"] = "unknown"


def _row_completeness_score(row: dict[str, str]) -> int:
    return sum(len(v) for k, v in row.items() if k not in {"id", "source", "manual_override"})


def _merge_duplicate_legacy(existing: dict[str, str], incoming: dict[str, str]) -> dict[str, str]:
    """Keep the richer record as base and fill blanks / combine notes."""
    if _row_completeness_score(incoming) > _row_completeness_score(existing):
        primary, secondary = dict(incoming), existing
    else:
        primary, secondary = dict(existing), incoming

    for col in schema.COLUMNS:
        if col in {"id", "source", "manual_override", "notes"}:
            continue
        if not primary[col] and secondary[col]:
            primary[col] = secondary[col]
        elif col in {"subjects", "degree_levels"} and secondary[col]:
            primary[col] = schema.format_multi_value(
                schema.parse_multi_value(primary[col]) + schema.parse_multi_value(secondary[col])
            )

    primary["notes"] = normalize.merge_non_empty([primary["notes"], secondary["notes"]])
    primary["id"] = schema.generate_id(primary["title"], primary["url"], primary["institute"])
    return primary


def legacy_app_curated_seeds(reference_date: date | None = None) -> list[dict[str, str]]:
    """Return the 5 original curated entries from app.py normalized to canonical schema."""
    _ = reference_date  # reserved for future cycle rollover logic
    today_iso = (reference_date or date.today()).isoformat()
    specs = [
        {
            "title": "NSF Graduate Research Fellowship Program (GRFP)",
            "institute": "National Science Foundation (NSF)",
            "type": "PhD Scholarship",
            "degree_levels": "Master's|PhD",
            "subjects": "Interdisciplinary|Engineering|Computer Science|Physics|Chemistry|Biology|Mathematics",
            "scope": "National",
            "mode": "Onsite",
            "country": "USA",
            "region": "North America",
            "city": "Alexandria",
            "latitude": "38.8048",
            "longitude": "-77.0469",
            "location_precision": "country",
            "deadline_date": "",
            "deadline_cycle": "Usually Oct–Nov (varies by field)",
            "deadline_status": "recurring_estimate",
            "timeline": "3 years of funding within a 5-year fellowship period",
            "stipend": "$37,000/year stipend + cost-of-education allowance",
            "funding_details": "Annual stipend + tuition/cost-of-education allowance",
            "eligibility": "US citizens, nationals, or permanent residents pursuing research-based STEM MS/PhD",
            "prof_acceptance_required": "no",
            "sop_required": "yes",
            "lor_required": "yes",
            "description": "Prestigious fellowship supporting outstanding graduate students in STEM.",
            "url": "https://www.nsfgrfp.org",
            "notes": "Migrated from initial app.py curated list. Verify current cycle dates on official site.",
        },
        {
            "title": "DAAD RISE Germany Research Internships",
            "institute": "DAAD",
            "type": "Internship",
            "degree_levels": "Undergrad",
            "subjects": "Biology|Chemistry|Physics|Computer Science|Engineering|Earth/Space",
            "scope": "International",
            "mode": "Onsite",
            "country": "Germany",
            "region": "Europe",
            "city": "Bonn",
            "latitude": "50.7374",
            "longitude": "7.0982",
            "location_precision": "country",
            "deadline_date": "",
            "deadline_cycle": "Usually Nov",
            "deadline_status": "recurring_estimate",
            "timeline": "8–12 weeks (summer)",
            "stipend": "€934+/month + benefits",
            "funding_details": "Monthly stipend + health insurance + travel allowance",
            "eligibility": "Undergraduate students in STEM from eligible countries",
            "prof_acceptance_required": "no",
            "sop_required": "yes",
            "lor_required": "yes",
            "description": "Paid summer research internships at German universities and research institutes.",
            "url": "https://www.daad.de/rise",
            "notes": "Migrated from initial app.py curated list. Verify current cycle dates on official site.",
        },
        {
            "title": "Fulbright Foreign Student Program",
            "institute": "Fulbright Program",
            "type": "PhD Scholarship",
            "degree_levels": "Master's|PhD",
            "subjects": "Interdisciplinary",
            "scope": "Global",
            "mode": "Onsite",
            "country": "Multiple",
            "region": "Global",
            "city": "",
            "latitude": "",
            "longitude": "",
            "location_precision": "global",
            "deadline_date": "",
            "deadline_cycle": "Varies by country",
            "deadline_status": "recurring_estimate",
            "timeline": "1–2+ years",
            "stipend": "Full funding (varies by commission)",
            "funding_details": "Tuition, airfare, living stipend, and health insurance",
            "eligibility": "Varies by home country Fulbright commission",
            "prof_acceptance_required": "no",
            "sop_required": "yes",
            "lor_required": "yes",
            "description": "Graduate study and research opportunities in the United States for international students.",
            "url": "https://fulbrightprogram.org",
            "notes": "Migrated from initial app.py curated list.",
        },
        {
            "title": "Google PhD Fellowship",
            "institute": "Google Research",
            "type": "Fellowship",
            "degree_levels": "PhD",
            "subjects": "Computer Science|AI/ML|Electrical/ECE",
            "scope": "Global",
            "mode": "Hybrid",
            "country": "Global",
            "region": "Global",
            "city": "",
            "latitude": "",
            "longitude": "",
            "location_precision": "global",
            "deadline_date": "",
            "deadline_cycle": "Typically Oct–Nov (varies by region)",
            "deadline_status": "recurring_estimate",
            "timeline": "Up to 2–3 years",
            "stipend": "$10,000+/year + mentorship (varies by region)",
            "funding_details": "Fellowship award + Google Research mentor",
            "eligibility": "PhD students in CS, AI, ML, and related fields",
            "prof_acceptance_required": "unknown",
            "sop_required": "yes",
            "lor_required": "yes",
            "description": "Supports promising PhD candidates conducting innovative research globally.",
            "url": "https://research.google/outreach/phd-fellowship/",
            "notes": "Migrated from initial app.py curated list.",
        },
        {
            "title": "CERN Summer Student Programme",
            "institute": "CERN",
            "type": "Internship",
            "degree_levels": "Undergrad|Master's",
            "subjects": "Physics|Engineering|Computer Science|Mathematics",
            "scope": "Global",
            "mode": "Onsite",
            "country": "Switzerland",
            "region": "Europe",
            "city": "Geneva",
            "latitude": "46.2330",
            "longitude": "6.0557",
            "location_precision": "institute",
            "deadline_date": "",
            "deadline_cycle": "Usually Jan (member/non-member cycles vary)",
            "deadline_status": "recurring_estimate",
            "timeline": "8–13 weeks (summer)",
            "stipend": "Paid daily subsistence allowance",
            "funding_details": "Stipend + travel allowance + housing assistance + insurance",
            "eligibility": "Bachelor's/Master's students in physics, engineering, CS, or math",
            "prof_acceptance_required": "no",
            "sop_required": "yes",
            "lor_required": "yes",
            "description": "Hands-on research and technical work on experiments and computing at CERN.",
            "url": "https://careers.cern/summer-student-programme",
            "notes": "Migrated from initial app.py curated list.",
        },
    ]

    rows: list[dict[str, str]] = []
    for spec in specs:
        row = schema.empty_row()
        row.update(spec)
        row["url"] = schema.normalize_url(row["url"])
        row["source"] = "curated_seed"
        row["manual_override"] = "true"
        row["http_status"] = "unchecked"
        row["last_verified"] = today_iso
        row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
        rows.append(row)
    return rows


def transform_legacy_row(
    raw: dict[str, str],
    geocoder: OfflineGeocoder,
    *,
    reference_date: date | None = None,
) -> tuple[dict[str, str] | None, str | None]:
    """Convert one raw legacy_notion_2022.csv dict into a canonical row or skip reason."""
    title = normalize.clean_whitespace(raw.get("Name"))
    raw_url = raw.get("Link to webpage") or ""
    url = normalize.repair_url(raw_url)
    if not url:
        return None, f"{title or '(untitled)'} — invalid/missing URL: {raw_url!r}"

    row = schema.empty_row()
    row["title"] = title or "Untitled Program"
    institute = normalize.clean_whitespace(raw.get("Institute"))
    row["institute"] = "" if institute in {"-", "NOT SPECIFIC"} else institute
    row["type"] = normalize.normalize_type(raw.get("Type"), row["title"])
    row["subjects"] = normalize.normalize_subjects(raw.get("Subject"))
    row["sub_discipline"] = normalize.clean_whitespace(raw.get("Sub-discipline"))
    row["degree_levels"] = normalize.normalize_degree_levels(raw.get("Eligibility Year"))
    row["scope"] = normalize.normalize_scope(raw.get("National/International"))
    row["mode"] = normalize.normalize_mode(raw.get("Online/Offline"))

    dl_date, dl_cycle, dl_status = normalize.parse_deadline(
        raw.get("Application Deadline"), reference_date=reference_date
    )
    row["deadline_date"] = dl_date
    row["deadline_cycle"] = dl_cycle
    row["deadline_status"] = dl_status

    row["timeline"] = normalize.clean_whitespace(raw.get("Internship Timeline"))
    start_raw = normalize.clean_whitespace(raw.get("Application Start Date"))
    row["application_start"] = "" if "not updated" in start_raw.lower() else start_raw

    stipend = normalize.clean_whitespace(raw.get("Stipends?"))
    row["stipend"] = "" if stipend.lower() in {"not mentioned", "no info", "no info available"} else stipend
    funding = normalize.clean_whitespace(raw.get("Funding for expenses"))
    row["funding_details"] = "" if funding.lower() in {"not mentioned", "no info", "no info available"} else funding

    elig_year = normalize.clean_whitespace(raw.get("Eligibility Year"))
    row["eligibility"] = "" if elig_year.lower() in {"not mentioned"} else elig_year
    row["prof_acceptance_required"] = normalize.normalize_tristate(raw.get("Requires acceptance from prof?"))
    row["sop_required"] = normalize.normalize_tristate(raw.get("SOP required?"))
    row["lor_required"] = normalize.normalize_tristate(raw.get("Requires LORs?"))

    cgpa = normalize.clean_whitespace(raw.get("CGPA cut-off, if any?"))
    row["cgpa_cutoff"] = "" if cgpa.lower() in {"not mentioned", "not mentioned, might be required."} else cgpa
    positions = normalize.clean_whitespace(raw.get("Number of positions"))
    row["positions"] = "" if positions.lower() in {"not mentioned"} else positions

    desc = normalize.clean_whitespace(raw.get("Short description"))
    row["description"] = "" if desc.lower() in {"not updated"} else desc
    row["url"] = url
    row["source"] = "legacy_notion"
    row["manual_override"] = "false"
    row["http_status"] = "unchecked"
    row["last_verified"] = ""

    comments = normalize.clean_whitespace(raw.get("Additional comments"))
    note_parts: list[str] = []
    if comments:
        note_parts.append(comments)
    raw_dl = normalize.clean_whitespace(raw.get("Application Deadline"))
    if raw_dl and any(w in raw_dl.lower() for w in ("terminated", "cancelled", "canceled")):
        note_parts.append(f"Legacy deadline note: {raw_dl}")
    if raw_url.strip() != url and "https://" in raw_url[8:]:
        note_parts.append("Sanitized malformed doubled URL from legacy Notion export.")
    row["notes"] = normalize.merge_non_empty(note_parts)

    _apply_location(row, geocoder, url)

    # Fix known legacy scope mismatch: SNBNCBS Kolkata is an Indian institute.
    if row["country"] == "India" and "bose.res.in" in url.lower():
        row["scope"] = "National"

    row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
    return row, None


def run_migration(
    legacy_csv: Path = LEGACY_CSV_DEFAULT,
    curated_seeds_csv: Path = CURATED_SEEDS_DEFAULT,
    output_csv: Path = OUTPUT_CSV_DEFAULT,
    overrides_path: Path = OVERRIDES_DEFAULT,
    cache_path: Path = CACHE_DEFAULT,
    *,
    allow_network: bool = False,
    reference_date: date | None = None,
) -> MigrationStats:
    """Execute full legacy migration and write canonical curated_seeds + opportunities CSVs."""
    geocoder = OfflineGeocoder(
        overrides_path=overrides_path,
        cache_path=cache_path,
        allow_network=allow_network,
    )

    with legacy_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))

    skipped: list[str] = []
    merged_dups: list[str] = []
    by_dedup_key: dict[tuple[str, str], dict[str, str]] = {}

    for raw in raw_rows:
        row, skip_reason = transform_legacy_row(raw, geocoder, reference_date=reference_date)
        if row is None:
            skipped.append(skip_reason or "unknown skip")
            continue

        # Deduplicate entries sharing the same URL AND near-identical program identity;
        # keep distinct programs hosted on the same portal (e.g. NIT Rourkela Course vs Internship).
        url_key = schema.url_match_key(row["url"])
        title_key = normalize.clean_whitespace(row["title"]).lower()
        # Collapse obvious duplicate rows that share the exact same URL unless clearly distinct types/courses.
        same_url_matches = [k for k in by_dedup_key if k[0] == url_key]
        if same_url_matches and row["type"] == by_dedup_key[same_url_matches[0]]["type"]:
            existing_key = same_url_matches[0]
            merged_dups.append(
                f"{row['title']} -> merged with {by_dedup_key[existing_key]['title']} ({url_key})"
            )
            by_dedup_key[existing_key] = _merge_duplicate_legacy(by_dedup_key[existing_key], row)
        elif same_url_matches and (
            "kupcinet" in title_key
            or "surge" in title_key
            or "surp" in title_key
            or "amgen" in title_key
        ):
            existing_key = same_url_matches[0]
            merged_dups.append(
                f"{row['title']} -> merged with {by_dedup_key[existing_key]['title']} ({url_key})"
            )
            by_dedup_key[existing_key] = _merge_duplicate_legacy(by_dedup_key[existing_key], row)
        else:
            by_dedup_key[(url_key, title_key)] = row

    legacy_rows = list(by_dedup_key.values())
    curated_rows = legacy_app_curated_seeds(reference_date=reference_date)

    # Combine curated seeds first (curated wins on URL collision).
    combined_by_url: dict[tuple[str, str], dict[str, str]] = {}
    for row in curated_rows:
        combined_by_url[(schema.url_match_key(row["url"]), row["title"].lower())] = row
    for row in legacy_rows:
        key = (schema.url_match_key(row["url"]), row["title"].lower())
        if key not in combined_by_url:
            combined_by_url[key] = row

    final_rows = sorted(
        combined_by_url.values(),
        key=lambda r: (r["source"] != "curated_seed", r["country"].lower(), r["title"].lower()),
    )

    geocoder.save_cache()
    schema.write_opportunities_csv(curated_seeds_csv, curated_rows, validate=True)
    schema.write_opportunities_csv(output_csv, final_rows, validate=True)

    geocoded_count = sum(1 for r in final_rows if r["latitude"] and r["longitude"])
    global_count = sum(1 for r in final_rows if r["location_precision"] == "global")
    missing_loc = sum(1 for r in final_rows if not r["latitude"] and r["location_precision"] != "global")

    return MigrationStats(
        raw_rows=len(raw_rows),
        migrated_legacy=len(legacy_rows),
        skipped_invalid_url=skipped,
        merged_duplicates=merged_dups,
        curated_seeds=len(curated_rows),
        total_output=len(final_rows),
        geocoded_count=geocoded_count,
        global_count=global_count,
        missing_location_count=missing_loc,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy CSV & app.py seeds to canonical schema.")
    parser.add_argument("--legacy-csv", type=Path, default=LEGACY_CSV_DEFAULT)
    parser.add_argument("--curated-seeds", type=Path, default=CURATED_SEEDS_DEFAULT)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV_DEFAULT)
    parser.add_argument("--overrides", type=Path, default=OVERRIDES_DEFAULT)
    parser.add_argument("--cache", type=Path, default=CACHE_DEFAULT)
    parser.add_argument(
        "--fetch-geocode",
        action="store_true",
        help="Allow rate-limited Nominatim lookups for entries missing from overrides/cache.",
    )
    args = parser.parse_args(argv)

    stats = run_migration(
        legacy_csv=args.legacy_csv,
        curated_seeds_csv=args.curated_seeds,
        output_csv=args.output,
        overrides_path=args.overrides,
        cache_path=args.cache,
        allow_network=args.fetch_geocode,
    )

    print(f"Raw legacy rows:      {stats.raw_rows}")
    print(f"Skipped invalid URLs: {len(stats.skipped_invalid_url)}")
    for item in stats.skipped_invalid_url:
        print(f"  - {item}")
    print(f"Merged duplicates:    {len(stats.merged_duplicates)}")
    for item in stats.merged_duplicates:
        print(f"  - {item}")
    print(f"Migrated legacy rows: {stats.migrated_legacy}")
    print(f"Curated seed rows:    {stats.curated_seeds}")
    print(f"Total output rows:    {stats.total_output}")
    print(f"Geocoded (lat/lon):   {stats.geocoded_count}")
    print(f"Global/Multiple:      {stats.global_count}")
    print(f"Missing location:     {stats.missing_location_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
