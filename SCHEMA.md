# Canonical Data Schema (`data/opportunities.csv`)

This document defines the strict 35-column contract enforced by `pipeline/schema.py` across legacy migration, curated seeds, automated scrapers, community issue PRs, and the Streamlit frontend.

## Formatting Conventions

- **Encoding:** UTF-8 (no BOM), LF line endings, RFC 4180 CSV quoting, header row matching `COLUMNS` order exactly.
- **Multi-value fields** (`degree_levels`, `subjects`): pipe-delimited (`|`), deduplicated, no surrounding spaces (e.g., `Undergrad|Master's`).
- **Dates** (`deadline_date`, `last_verified`): ISO `YYYY-MM-DD`, or empty string if unknown.
- **Booleans** (`manual_override`): lowercase `true` or `false`.
- **Coordinates** (`latitude`, `longitude`): decimal degrees; either both populated (`-90 <= lat <= 90`, `-180 <= lon <= 180`) or both empty (e.g. `global` / `unknown` precision).
- **IDs** (`id`): deterministic lowercase slug + 8-char SHA-1 suffix derived from `url_match_key(url)` (or normalized `institute` when URL is absent) combined with normalized `title`. Format: `^[a-z0-9]+(?:-[a-z0-9]+)*-[0-9a-f]{8}$`.

## Columns (35)

| # | Column | Required | Allowed Values / Format | Notes |
|---|--------|----------|-------------------------|-------|
| 1 | `id` | Yes | Unique slug + 8-hex hash | Generated via `pipeline.schema.generate_id()` |
| 2 | `title` | Yes | Non-empty string | Official program name |
| 3 | `institute` | No | String | Host university, lab, company, or agency |
| 4 | `type` | Yes | `Internship`, `PhD Scholarship`, `Fellowship`, `Scholarship`, `Training/School`, `Research Program`, `Postdoc`, `Course` | Normalized category |
| 5 | `degree_levels` | No | Pipe-separated subset of `Undergrad`, `Master's`, `PhD`, `Postdoc`, `High School`, `Any` | Eligible applicant level(s) |
| 6 | `subjects` | No | Pipe-separated subset of `Biology`, `Chemistry`, `Physics`, `Mathematics`, `Computer Science`, `AI/ML`, `Engineering`, `Electrical/ECE`, `Earth/Space`, `Materials`, `Biomedical`, `Interdisciplinary`, `Other` | Broad STEM tags |
| 7 | `sub_discipline` | No | String | Fine-grained topics (e.g., `Quantum Optics`) |
| 8 | `scope` | No | `National`, `International`, `Global`, or empty | Geographic eligibility scope |
| 9 | `mode` | No | `Onsite`, `Online`, `Hybrid`, or empty | Attendance mode |
| 10 | `country` | No | String | Host country name, `Multiple`, or `Global` |
| 11 | `region` | No | `North America`, `Europe`, `Asia`, `Oceania`, `South America`, `Africa`, `Middle East`, `Global`, `Multiple`, or empty | Macro-region for filtering |
| 12 | `city` | No | String | Host city when known |
| 13 | `latitude` | No | Float `[-90, 90]` or empty | Must be paired with `longitude` |
| 14 | `longitude` | No | Float `[-180, 180]` or empty | Must be paired with `latitude` |
| 15 | `location_precision` | No | `institute`, `city`, `country`, `global`, `unknown`, or empty | Coordinate accuracy tier |
| 16 | `deadline_date` | No | `YYYY-MM-DD` or empty | Exact next/known deadline date |
| 17 | `deadline_cycle` | No | String | Recurring window (e.g., `Usually Nov–Dec`, `Rolling`) |
| 18 | `deadline_status` | No | `open`, `upcoming`, `closed`, `rolling`, `recurring_estimate`, `unknown`, or empty | Current deadline state |
| 19 | `timeline` | No | String | Program duration / season |
| 20 | `application_start` | No | String (`YYYY-MM-DD` or free text) | Typical opening date |
| 21 | `stipend` | No | String | Stipend / award summary |
| 22 | `funding_details` | No | String | Travel, lodging, tuition, full funding, etc. |
| 23 | `eligibility` | No | String | Citizenship, year of study, prerequisites |
| 24 | `prof_acceptance_required` | No | `yes`, `no`, `varies`, `unknown`, or empty | Prior supervisor acceptance needed? |
| 25 | `sop_required` | No | `yes`, `no`, `varies`, `unknown`, or empty | Statement of purpose / motivation letter? |
| 26 | `lor_required` | No | `yes`, `no`, `varies`, `unknown`, or empty | Letters of recommendation required? |
| 27 | `cgpa_cutoff` | No | String | Minimum GPA/CGPA if stated |
| 28 | `positions` | No | String | Cohort size / acceptance notes |
| 29 | `description` | No | String | Short summary of the opportunity |
| 30 | `url` | Yes | Valid `http://` or `https://` URL | Official program or application link |
| 31 | `source` | Yes | Non-empty identifier | e.g., `curated_seed`, `legacy_notion`, `community_issue`, `<adapter>` |
| 32 | `manual_override` | Yes | `true` or `false` | When `true`, automated scrapers must not overwrite content fields |
| 33 | `http_status` | No | `unchecked`, `ok`, `redirect`, `broken_404`, `broken_other`, `blocked_or_gated`, `network_error`, or empty | Last link-check classification |
| 34 | `last_verified` | No | `YYYY-MM-DD` or empty | Date last checked or reviewed |
| 35 | `notes` | No | String | Extra caveats or curator comments |

## Conflict & Merge Policy

1. Rows with `manual_override == "true"` or `source` in `{"curated_seed", "legacy_notion", "community_issue", "manual"}` are protected: automated scrapers may **never** overwrite their content fields.
2. Scrapers may append newly discovered deduplicated records (matched first by `url_match_key(url)`, then normalized `(title, institute)`).
3. Link-health checks only update `http_status` and `last_verified` (and propose reviewable PR diffs).
4. Curated edits and community submissions enter `data/opportunities.csv` via pull request only.
