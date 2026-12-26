# stemcompass

**Global interactive map of STEM scholarships, fellowships, internships, PhD programs, and postdocs.**

Built with **Streamlit** and **Plotly MapLibre** (`open-street-map` tiles, no API key required), **STEMCompass** serves a verified, schema-enforced dataset maintained through open-source automation and PR-reviewed community contributions.

> Formerly named `sci-intern-db` — renamed to **STEMCompass** to reflect coverage beyond undergrad internships (PhD scholarships, postdocs, fellowships, summer schools, industry research, and global/remote programs).

---

## Highlights

- **Interactive MapLibre World Map** (`scatter_map`) with city/institute-level coordinates, deterministic jitter for stacked city hubs, and an optional clustering toggle.
- **Dedicated Discovery Views:** *World Map*, *Closing Soon (≤ 60 days)*, *Global / Remote*, *All Listings*, and *Shortlist*.
- **Multi-Facet Filtering:** keyword search, opportunity type, degree level, STEM subject, region, country, mode (`Onsite`/`Online`/`Hybrid`), deadline status, funding-only, closing-soon, and application requirements (SOP, LOR, professor acceptance).
- **Student Exports:** session-based shortlist/bookmarks with **CSV** and **RFC 5545 `.ics` calendar** deadline downloads.
- **Zero Runtime Scraping:** `app.py` reads the local canonical CSV ([data/opportunities.csv](data/opportunities.csv)) with Streamlit caching — fast, reliable, and free of runtime geocoding calls.
- **Automated, PR-Only Maintenance:** GitHub Actions refreshes open sources monthly, checks link health weekly, validates every PR via CI, and turns structured Issue Forms into reviewable PRs.

---

## Current Dataset Snapshot

- **299** schema-valid opportunities across **32 countries** (`267` pinned on the map + `32` Global/Multiple, `0` missing locations).
- **Coverage:** High School, Undergrad, Master's, PhD, and Postdoc levels across academic institutes, national labs, industry research groups, and remote open-source programs.
- **Full schema contract:** see [SCHEMA.md](SCHEMA.md) (35 canonical columns, pipe-delimited multi-values, deterministic IDs, conflict/merge rules).
- **Data source accessibility audit:** see [pipeline/sources/SOURCES.md](pipeline/sources/SOURCES.md).

### Data Sourcing Policy

- Uses only plain HTTP / RSS / raw GitHub Markdown / structured JSON feeds (`zapply_research`, `simplify_research`, `oss_programs`, `opportunities_circle_rss`, `scholars4dev_rss`).
- **Never bypasses** access controls, anti-bot gates, or CAPTCHAs — gated or JS-only portals (e.g., EURAXESS, FindAPhD, NSF REU, DAAD interim, Zintellect SPA) are skipped transparently and covered instead through [data/curated_seeds.csv](data/curated_seeds.csv).
- **Curated protection:** rows with `manual_override=true` or curated sources (`curated_seed`, `legacy_notion`, `community_issue`, `manual`) are never overwritten by automated scrapers; conflicting updates are logged as proposals in the PR summary for human review.

---

## Architecture

```text
├── app.py                         # Thin Streamlit + Plotly MapLibre UI
├── src/                           # UI-independent pure-Python helpers
│   ├── data_loader.py             # CSV load, derived fields, KPIs
│   ├── filters.py                 # Multi-facet filtering & view selectors
│   ├── map_utils.py               # Deterministic jitter & grid clustering
│   └── exports.py                 # CSV, .ics calendar, Issue Form URLs
├── pipeline/                      # Automated data pipeline (stdlib-first)
│   ├── schema.py                  # 35-col contract, IDs, validators, CLI
│   ├── normalize.py               # Messy-value & deadline normalization
│   ├── geocoder.py                # Override -> cache -> 1 req/s Nominatim
│   ├── merge.py                   # Protected merge & dedup engine
│   ├── link_checker.py            # Polite HEAD->GET HTTP classifier
│   ├── migrate_legacy.py          # Legacy Notion CSV migrator
│   ├── issue_to_pr.py             # GitHub Issue Form -> CSV PR patch
│   ├── run_pipeline.py            # Unified CLI (full | links | migrate)
│   └── sources/                   # Non-bypassing source adapters + SOURCES.md
├── data/
│   ├── opportunities.csv          # Canonical master dataset
│   ├── curated_seeds.csv          # Override-protected flagship programs
│   ├── geocode_overrides.json     # Manual campus/city/country coordinates
│   ├── geocode_cache.json         # Committed Nominatim lookup cache
│   └── sources/legacy_notion_2022.csv
├── .github/
│   ├── ISSUE_TEMPLATE/            # submit_opportunity.yml & report_outdated.yml
│   └── workflows/                 # CI, monthly scrape, weekly links, issue->PR
├── tests/                         # Stdlib unittest suite + fixtures
├── SCHEMA.md                      # Canonical schema documentation
├── notion_scraper.py              # Retained manual reference script (not in CI)
├── requirements.txt               # Slim Streamlit Cloud runtime deps
└── requirements-dev.txt           # CI/dev optional deps (pytest, PyYAML)
```

---

## Run Locally

```bash
git clone https://github.com/Anjaney10/stemcompass.git
cd stemcompass

pip install -r requirements.txt
streamlit run app.py
```

---

## Tests & Validation

Core `pipeline/` and `src/` modules and the test suite rely on Python's standard library (no third-party install required locally; Streamlit `AppTest` smoke tests run automatically in CI when `streamlit` is installed):

```bash
# Run full unit test suite
python3 -m unittest discover -s tests -v

# Validate canonical CSV datasets
python3 -m pipeline.schema data/opportunities.csv
python3 -m pipeline.schema data/curated_seeds.csv
```

---

## Pipeline CLI

```bash
# Dry-run full scrape & merge without modifying files or calling Nominatim
python3 -m pipeline.run_pipeline --mode full --skip-links --skip-geocode --dry-run

# Refresh opportunities and write a PR-ready Markdown report
python3 -m pipeline.run_pipeline --mode full --report-path report.md

# Run polite HTTP link health checks (limit optional for spot checks)
python3 -m pipeline.run_pipeline --mode links --limit 25 --dry-run

# Re-run legacy Notion snapshot migration offline
python3 -m pipeline.run_pipeline --mode migrate --skip-geocode
```

*(Note: [notion_scraper.py](notion_scraper.py) is retained purely as a manual reference script and requires optional Playwright installation if run manually.)*

---

## Contributing

- **Add an opportunity:** open a [Submit STEM Opportunity](https://github.com/Anjaney10/stemcompass/issues/new?template=submit_opportunity.yml) issue — automation validates your entry against `SCHEMA.md` and opens a reviewable PR.
- **Flag an error or broken link:** click **Report Outdated** inside the app's detail panel (pre-fills the opportunity ID & URL) or use the [Report Broken Link or Outdated Info](https://github.com/Anjaney10/stemcompass/issues/new?template=report_outdated.yml) template.
- **Code / scraper PRs:** keep automated adapters plain-HTTP and non-bypassing, add offline fixture tests in `tests/`, and ensure `python3 -m unittest discover -s tests -v` passes.
