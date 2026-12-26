"""Offline fixture unit tests for all Phase 4 source adapters."""

from __future__ import annotations

import json
import unittest
from datetime import date

from pipeline import schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources import (
    OpportunitiesCircleRssAdapter,
    OpenSourceProgramsAdapter,
    Scholars4DevRssAdapter,
    SimplifyResearchAdapter,
    ZapplyResearchAdapter,
)

ZAPPLY_FIXTURE = """
## Website & Autofill Extension
* [Discord](https://discord.gg/fake)

## North America
#### <img src="images/flags/us.png" width="15"> USA
  * [LPI Summer Intern Program in Planetary Science](https://www.lpi.usra.edu/lpiintern/application/), for both national and international students.
  * [QRLSSP Summer Program](https://mcmsc.asu.edu/), Arizona State University: Only for US Citizens / Permanent Residents

## Europe
#### <img src="images/flags/de.png" width="15"> Germany
  * [Warwick Statistics Internship Scheme](https://warwick.ac.uk/fac/sci/statistics/research/internships/), University of Warwick
  * [HZDR Dresden Summer Program](https://www.hzdr.de/db/Cms?pOid=34387), Germany

## Worldwide
#### 🌍 Multiple Countries
  * [Global Research Grant](https://example.org/global-grant)

## Contributors
  * [Ignore Me](https://example.org/ignore)
"""

OSS_FIXTURE = """
## Featured Program: 30 Days Coding
[30 Days Coding](https://30dayscoding.com) promo text.

## Major Open Source Programs
| Name | Stipend | Timeline | Eligibility | Application Process | Tech Stack/Focus |
|------|---------|----------|-------------|---------------------|-------------------|
| [LFX Mentorship](https://lfx.linuxfoundation.org/tools/mentorship/) | Yes | Multiple batches | Varies by project | [Apply](https://lfx.linuxfoundation.org/) | Cloud Native, Systems |
| [MLH Fellowship](https://fellowship.mlh.io/) | Yes | Spring, Summer, Fall | University students | [Apply](https://fellowship.mlh.io/) | Open Source |
| [30 Days Coding](https://30dayscoding.com) | No | Rolling | All | Apply | Web |

## Seasonal Programs and Competitions
| Name | Rewards | Timeline | Eligibility | Focus |
|------|---------|----------|-------------|-------|
| [Hacktoberfest](https://hacktoberfest.digitalocean.com/) | Swag | Oct | All | Open source |
"""

SCHOLARS4DEV_RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Scholars4Dev</title>
  <item>
    <title>New Scholarships in the USA, Denmark, Taiwan and Japan</title>
    <link>https://www.scholars4dev.com/weekly-1/</link>
    <description>Roundup</description>
    <category>Weekly Roundup</category>
  </item>
  <item>
    <title>Africa Scholarship Programme at Wageningen University</title>
    <link>https://www.scholars4dev.com/wageningen-closed/</link>
    <description>Closed</description>
    <category>Closed</category>
  </item>
  <item>
    <title>ASEAN Undergraduate Scholarships at National University of Singapore</title>
    <link>https://www.scholars4dev.com/asean-nus/</link>
    <description>&lt;p&gt;Full tuition and stipend for undergraduate STEM and other fields.&lt;/p&gt;</description>
    <category>Singapore</category>
    <category>January-March Deadline</category>
  </item>
</channel></rss>
"""

OC_RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>OpportunitiesCircle</title>
  <item>
    <title>Edinburgh Online MBA Diversity Scholarships 2027 in UK</title>
    <link>https://www.opportunitiescircle.com/mba/</link>
    <description>MBA award</description>
    <category>Scholarships</category>
    <category>MBA</category>
  </item>
  <item>
    <title>UNESCO Prize for Global Citizenship 2027</title>
    <link>https://www.opportunitiescircle.com/prize/</link>
    <description>Prize</description>
    <category>Competitions</category>
  </item>
  <item>
    <title>NSTC International Internship 2027 in Taiwan | Paid Internships</title>
    <link>https://www.opportunitiescircle.com/nstc-taiwan/</link>
    <description>&lt;p&gt;Paid research internship for Master's and PhD students in science.&lt;/p&gt;</description>
    <category>Internships</category>
    <category>Taiwan</category>
    <category>Feb 2027</category>
  </item>
</channel></rss>
"""


def _make_simplify_fixture() -> str:
    return json.dumps(
        [
            {
                "company_name": "Acme Quantum",
                "title": "Quantum Research Intern",
                "category": "Hardware",
                "active": True,
                "is_visible": True,
                "date_posted": 1000,
                "locations": ["Boston, MA"],
                "terms": ["Summer 2027"],
                "degrees": ["Master's", "PhD"],
                "url": "https://jobs.example.com/quantum-1",
                "sponsorship": "Offers Sponsorship",
            },
            {
                "company_name": "Acme Quantum",
                "title": "Photonics Research Scientist Intern",
                "category": "Hardware",
                "active": True,
                "is_visible": True,
                "date_posted": 900,
                "locations": ["Remote in USA"],
                "terms": ["Summer 2027"],
                "degrees": ["PhD"],
                "url": "https://jobs.example.com/quantum-2",
                "sponsorship": "Other",
            },
            {
                "company_name": "Acme Quantum",
                "title": "Extra Research Intern Should Cap",
                "category": "AI/ML/Data",
                "active": True,
                "is_visible": True,
                "date_posted": 800,
                "locations": ["NYC"],
                "terms": ["Summer 2027"],
                "degrees": ["PhD"],
                "url": "https://jobs.example.com/quantum-3",
            },
            {
                "company_name": "ShopCo",
                "title": "UX Research Intern",
                "category": "Product",
                "active": True,
                "is_visible": True,
                "date_posted": 1200,
                "locations": ["SF"],
                "url": "https://jobs.example.com/ux",
            },
            {
                "company_name": "OldLab",
                "title": "AI Research Intern",
                "category": "AI/ML/Data",
                "active": False,
                "is_visible": True,
                "date_posted": 1500,
                "locations": ["London, UK"],
                "url": "https://jobs.example.com/inactive",
            },
            {
                "company_name": "BioAI",
                "title": "Bioinformatics Research Intern",
                "category": "AI/ML/Data",
                "active": True,
                "is_visible": True,
                "date_posted": 1100,
                "locations": ["London, UK"],
                "terms": ["Summer 2027"],
                "degrees": ["Bachelor's", "Master's"],
                "url": "https://jobs.example.com/bioai",
            },
        ]
    )


class SourcesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.geocoder = OfflineGeocoder(
            overrides_path="data/geocode_overrides.json",
            cache_path="data/geocode_cache.json",
            allow_network=False,
        )

    def test_zapply_research_parser_and_warwick_fix(self) -> None:
        rows = ZapplyResearchAdapter().parse(ZAPPLY_FIXTURE, self.geocoder)
        self.assertEqual(len(rows), 5)
        self.assertEqual(schema.validate_dataset(rows), [])
        by_title = {r["title"]: r for r in rows}
        self.assertEqual(by_title["LPI Summer Intern Program in Planetary Science"]["city"], "Houston")
        self.assertEqual(by_title["QRLSSP Summer Program"]["scope"], "National")
        # Warwick misplaced under Germany in upstream README must map to UK.
        self.assertEqual(by_title["Warwick Statistics Internship Scheme"]["country"], "UK")
        self.assertEqual(by_title["Global Research Grant"]["location_precision"], "global")

    def test_oss_programs_skips_promos_and_competitions(self) -> None:
        rows = OpenSourceProgramsAdapter().parse(OSS_FIXTURE, self.geocoder)
        titles = [r["title"] for r in rows]
        self.assertEqual(titles, ["LFX Mentorship", "MLH Fellowship"])
        self.assertEqual(schema.validate_dataset(rows), [])
        self.assertEqual(rows[0]["mode"], "Online")
        self.assertEqual(rows[1]["type"], "Fellowship")

    def test_simplify_research_filters_and_caps_per_company(self) -> None:
        adapter = SimplifyResearchAdapter(max_items=10, max_per_company=2)
        rows = adapter.parse(_make_simplify_fixture(), self.geocoder)
        self.assertEqual(len(rows), 3)
        self.assertEqual(schema.validate_dataset(rows), [])
        # Sorted newest first: BioAI (1100), Acme Quantum 1 (1000), Acme Quantum 2 (900)
        self.assertIn("BioAI", rows[0]["title"])
        self.assertEqual(rows[0]["country"], "UK")
        self.assertEqual(rows[1]["country"], "USA")
        self.assertEqual(rows[2]["mode"], "Online")
        self.assertEqual(rows[2]["country"], "USA")

    def test_scholars4dev_rss_skips_roundups_and_closed(self) -> None:
        rows = Scholars4DevRssAdapter().parse(SCHOLARS4DEV_RSS_FIXTURE, self.geocoder)
        self.assertEqual(len(rows), 1)
        self.assertEqual(schema.validate_dataset(rows), [])
        self.assertEqual(rows[0]["country"], "Singapore")
        self.assertEqual(rows[0]["deadline_cycle"], "January-March Deadline")

    def test_opportunities_circle_rss_filters_mba_and_prizes(self) -> None:
        rows = OpportunitiesCircleRssAdapter().parse(OC_RSS_FIXTURE, self.geocoder)
        self.assertEqual(len(rows), 1)
        self.assertEqual(schema.validate_dataset(rows), [])
        self.assertEqual(rows[0]["type"], "Internship")
        self.assertEqual(rows[0]["country"], "Taiwan")
        self.assertEqual(rows[0]["stipend"], "Paid (check official call)")

    def test_adapter_fetch_degrades_gracefully_on_error(self) -> None:
        def boom(url: str) -> str:
            raise OSError(f"network down for {url}")

        res = Scholars4DevRssAdapter().fetch(self.geocoder, fetcher=boom, reference_date=date(2026, 12, 26))
        self.assertEqual(res.rows, [])
        self.assertIn("OSError", res.error)

    def test_rss_adapter_rejects_malformed_xml_gracefully(self) -> None:
        res = OpportunitiesCircleRssAdapter().fetch(
            self.geocoder,
            fetcher=lambda _u: "<not valid xml",
        )
        self.assertEqual(res.rows, [])
        self.assertTrue(res.error)


if __name__ == "__main__":
    unittest.main()
