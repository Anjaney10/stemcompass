"""Unit tests for src.data_loader."""

from __future__ import annotations

import unittest
from datetime import date

from pipeline import schema
from src import data_loader


class DataLoaderTest(unittest.TestCase):
    def test_enrich_record_derives_closing_soon_and_funding_and_mappable(self) -> None:
        raw = schema.empty_row()
        raw.update(
            {
                "id": schema.generate_id("Sample", "https://example.org"),
                "title": "Sample",
                "type": "Internship",
                "degree_levels": "Undergrad|Master's",
                "subjects": "Physics|AI/ML",
                "country": "Germany",
                "latitude": "50.7374",
                "longitude": "7.0982",
                "location_precision": "city",
                "deadline_date": "2027-01-25",
                "stipend": "EUR 1,000/month",
                "url": "https://example.org",
                "source": "curated_seed",
                "manual_override": "true",
                "http_status": "ok",
            }
        )
        ref = date(2026, 12, 26)
        rec = data_loader.enrich_record(raw, reference_date=ref, closing_soon_days=60)
        self.assertEqual(rec["degree_list"], ["Undergrad", "Master's"])
        self.assertEqual(rec["subject_list"], ["Physics", "AI/ML"])
        self.assertTrue(rec["is_mappable"])
        self.assertFalse(rec["is_global_or_remote"])
        self.assertTrue(rec["has_funding"])
        self.assertEqual(rec["days_until_deadline"], 30)
        self.assertTrue(rec["is_closing_soon"])
        self.assertEqual(rec["data_freshness"], "verified")

    def test_closing_soon_boundaries(self) -> None:
        ref = date(2026, 12, 26)
        cases = [
            ("2026-12-26", 0, True),
            ("2027-02-24", 60, True),
            ("2027-02-25", 61, False),
            ("2026-12-25", -1, False),
            ("", None, False),
        ]
        for dl, exp_days, exp_soon in cases:
            raw = schema.empty_row()
            raw["deadline_date"] = dl
            rec = data_loader.enrich_record(raw, reference_date=ref, closing_soon_days=60)
            self.assertEqual(rec["days_until_deadline"], exp_days)
            self.assertEqual(rec["is_closing_soon"], exp_soon)

    def test_load_real_opportunities_csv_and_kpis(self) -> None:
        records = data_loader.load_opportunities(
            "data/opportunities.csv",
            reference_date=date(2026, 12, 26),
        )
        self.assertEqual(len(records), 299)
        kpis = data_loader.compute_kpis(records, shortlist_ids={records[0]["id"]})
        self.assertEqual(kpis["total"], 299)
        self.assertEqual(kpis["mappable"], 267)
        self.assertGreaterEqual(kpis["global_or_remote"], 32)
        self.assertEqual(kpis["shortlisted"], 1)
        opts = data_loader.filter_options(records)
        self.assertIn("PhD Scholarship", opts["types"])
        self.assertIn("Postdoc", opts["degree_levels"])


if __name__ == "__main__":
    unittest.main()
