"""Unit tests for src.exports."""

from __future__ import annotations

import csv
import io
import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from pipeline import schema
from src import data_loader, exports


class ExportsTest(unittest.TestCase):
    def _sample(self) -> list[dict]:
        r1 = schema.empty_row()
        r1.update(
            {
                "id": "daad-rise-12345678",
                "title": "DAAD RISE, Germany; Summer",
                "institute": "DAAD",
                "type": "Internship",
                "city": "Bonn",
                "country": "Germany",
                "deadline_date": "2027-01-31",
                "stipend": "EUR 992/month",
                "url": "https://www.daad.de/rise",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )
        r2 = schema.empty_row()
        r2.update(
            {
                "id": "no-date-abcdef12",
                "title": "Rolling Lab",
                "type": "Internship",
                "url": "https://example.org/rolling",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )
        return [data_loader.enrich_record(r1), data_loader.enrich_record(r2)]

    def test_csv_export_uses_canonical_columns_only(self) -> None:
        raw_bytes = exports.records_to_csv_bytes(self._sample())
        reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8")))
        self.assertEqual(tuple(reader.fieldnames or ()), schema.COLUMNS)
        rows = list(reader)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["id"], "daad-rise-12345678")

    def test_ics_export_valid_rfc5545_and_skips_undated(self) -> None:
        ics = exports.records_to_ics_bytes(
            self._sample(),
            now_utc=datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc),
        ).decode("utf-8")
        self.assertIn("BEGIN:VCALENDAR\r\n", ics)
        self.assertIn("END:VCALENDAR\r\n", ics)
        self.assertEqual(ics.count("BEGIN:VEVENT"), 1)
        self.assertIn("UID:daad-rise-12345678@stemcompass\r\n", ics)
        self.assertIn("DTSTART;VALUE=DATE:20270131\r\n", ics)
        self.assertIn("DTEND;VALUE=DATE:20270201\r\n", ics)
        self.assertIn(r"SUMMARY:Deadline: DAAD RISE\, Germany\; Summer" + "\r\n", ics)
        self.assertNotIn("no-date-abcdef12", ics)

    def test_escape_ics_text(self) -> None:
        self.assertEqual(exports.escape_ics_text("a\\b;c,d\ne"), r"a\\b\;c\,d\ne")

    def test_issue_urls_target_stemcompass_and_encode_params(self) -> None:
        submit_url = exports.build_submit_issue_url()
        self.assertTrue(submit_url.startswith("https://github.com/Anjaney10/stemcompass/issues/new?"))
        self.assertEqual(parse_qs(urlsplit(submit_url).query)["template"], ["submit_opportunity.yml"])

        report_url = exports.build_report_issue_url(self._sample()[0])
        qs = parse_qs(urlsplit(report_url).query)
        self.assertEqual(qs["template"], ["report_outdated.yml"])
        self.assertEqual(qs["opp_id"], ["daad-rise-12345678"])
        self.assertEqual(qs["evidence_url"], ["https://www.daad.de/rise"])


if __name__ == "__main__":
    unittest.main()
