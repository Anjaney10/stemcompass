"""Unit tests for src.filters."""

from __future__ import annotations

import unittest
from datetime import date

from pipeline import schema
from src import data_loader, filters


def _rec(**kw: str) -> dict:
    raw = schema.empty_row()
    raw.update(kw)
    if not raw["id"]:
        raw["id"] = schema.generate_id(raw["title"] or "opp", raw["url"] or "https://example.org")
    return data_loader.enrich_record(raw, reference_date=date(2026, 12, 26), closing_soon_days=60)


class FiltersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.records = [
            _rec(
                title="CERN Summer Student",
                institute="CERN",
                type="Internship",
                degree_levels="Undergrad|Master's",
                subjects="Physics|Computer Science",
                country="Switzerland",
                region="Europe",
                mode="Onsite",
                stipend="CHF 90/day",
                deadline_date="2027-01-20",
                deadline_status="upcoming",
                sop_required="yes",
                lor_required="yes",
                prof_acceptance_required="no",
                latitude="46.233",
                longitude="6.0557",
                location_precision="institute",
            ),
            _rec(
                title="Google Summer of Code",
                institute="Google",
                type="Internship",
                degree_levels="Undergrad|Any",
                subjects="Computer Science|AI/ML",
                scope="Global",
                country="Global",
                region="Global",
                mode="Online",
                stipend="PPP stipend",
                deadline_date="2027-03-31",
                deadline_status="upcoming",
                sop_required="yes",
                lor_required="no",
                prof_acceptance_required="no",
                location_precision="global",
            ),
            _rec(
                title="EMBL PhD Programme",
                institute="EMBL",
                type="PhD Scholarship",
                degree_levels="PhD",
                subjects="Biology|Biomedical",
                country="Germany",
                region="Europe",
                mode="Onsite",
                stipend="",
                funding_details="",
                deadline_date="2027-01-05",
                deadline_status="upcoming",
                sop_required="yes",
                lor_required="yes",
                prof_acceptance_required="no",
                latitude="49.3834",
                longitude="8.7073",
                location_precision="institute",
            ),
        ]

    def test_multi_facet_and_keyword_filters(self) -> None:
        res = filters.filter_opportunities(
            self.records,
            filters.FilterCriteria(regions=("Europe",), funding_only=True, keyword="physics"),
        )
        self.assertEqual([r["title"] for r in res], ["CERN Summer Student"])

        or_deg = filters.filter_opportunities(
            self.records,
            filters.FilterCriteria(degree_levels=("PhD", "Any")),
        )
        self.assertEqual(len(or_deg), 2)

        no_lor = filters.filter_opportunities(self.records, filters.FilterCriteria(lor_required="no"))
        self.assertEqual([r["title"] for r in no_lor], ["Google Summer of Code"])

    def test_empty_results(self) -> None:
        res = filters.filter_opportunities(
            self.records,
            filters.FilterCriteria(keyword="nonexistent-quantum-banana"),
        )
        self.assertEqual(res, [])

    def test_closing_soon_and_global_views(self) -> None:
        soon = filters.closing_soon_opportunities(self.records)
        # Sorted soonest first: EMBL (10 days), CERN (25 days); GSoC is 95 days out.
        self.assertEqual([r["title"] for r in soon], ["EMBL PhD Programme", "CERN Summer Student"])

        glob = filters.global_or_remote_opportunities(self.records)
        self.assertEqual([r["title"] for r in glob], ["Google Summer of Code"])


if __name__ == "__main__":
    unittest.main()
