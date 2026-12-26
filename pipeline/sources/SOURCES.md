# Data Source Accessibility Audit

Probed on **2026-12-26** using plain HTTP (`urllib`, honest `User-Agent: sci-intern-db-probe/1.0`; project subsequently renamed to **stemcompass**). No anti-bot bypass, proxy, headless stealth browser, or CAPTCHA workaround is used.

## Active Adapters (Verified Accessible)

| Adapter | Source URL | Format | Status | Notes |
|---------|------------|--------|--------|-------|
| `zapply_research` | `https://raw.githubusercontent.com/zapplyjobs/Research-Internships-for-Undergraduates/main/README.md` | Raw Markdown | `200 OK` | Curated global undergrad research internship list organized by region/country; ~80 entries. |
| `oss_programs` | `https://raw.githubusercontent.com/deepanshu1422/List-Of-Open-Source-Internships-Programs/master/README.md` | Raw Markdown table | `200 OK` | Structured table of major paid open-source mentorship/internship programs (skips sponsored promo text & coding contests). |
| `simplify_research` | `https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json` | Structured JSON | `200 OK` | Daily-updated industry internships (5,469 active); filtered to research/fellowship/quantum/robotics/computational/bioinformatics roles, diversified across companies and capped (default `60`). |
| `scholars4dev_rss` | `https://www.scholars4dev.com/feed/` | RSS XML | `200 OK` | Scholarship listings; skips roundup/listicle posts (`Weekly Roundup`, `List of`, `Top 10`, `Closed`). |
| `opportunities_circle_rss` | `https://www.opportunitiescircle.com/feed/` | RSS XML | `200 OK` | Filtered to individual `Scholarships` / `Internships` / `Exchange Programs`; excludes `MBA`, `Competitions`, `Conferences`, `Online Courses`, and `Prizes`. |

## Skipped / Unavailable Sources (Not Bypassed)

| Candidate | URL | Probe Result | Reason Skipped |
|-----------|-----|--------------|----------------|
| EURAXESS Jobs RSS | `https://euraxess.ec.europa.eu/jobs/search/rss` | `HTTP 403 Forbidden` | Access denied to plain HTTP client. |
| EURAXESS Funding RSS | `https://euraxess.ec.europa.eu/funding/search/rss` | `HTTP 403 Forbidden` | Access denied to plain HTTP client. |
| FindAPhD | `https://www.findaphd.com/phds/` | `HTTP 403 Forbidden` | Bot/access restriction on plain HTTP client. |
| NSF REU Search | `https://www.nsf.gov/funding/initiatives/reu/search` | `HTTP 202` (empty body) | Challenge/empty response to plain HTTP client; skipped instead of bypassing. |
| DAAD Scholarship DB | `https://www2.daad.de/deutschland/stipendium/datenbank/en/21148-scholarship-database/` | Redirects to `daad-interim.de` | Interim landing page at probe time; flagship DAAD programs are maintained in `data/curated_seeds.csv`. |
| Zintellect Catalog | `https://www.zintellect.com/catalog` | `200 OK` (SPA shell) | Client-side JS catalog with only 2 static `/Opportunity/Details` links in HTML; flaky to parse without headless browser. |
| `anu0012/awesome-computer-science-opportunities` | GitHub raw `master` | `200 OK` | Mostly coding platforms, MOOCs, hackathons, and older links; kept out of v1 to preserve quality-first signal. |

> Flagship programs hosted on gated/JS-heavy portals (DAAD, NSF GRFP, CERN, Fulbright, Marie Skłodowska-Curie, etc.) are maintained cleanly in `data/curated_seeds.csv`.
