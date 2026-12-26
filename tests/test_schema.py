"""Unit tests for pipeline.schema."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pipeline import schema


def _sample_row(**overrides: str) -> dict[str, str]:
    row = schema.empty_row()
    row.update(
        {
            "title": "DAAD RISE Germany Research Internships",
            "institute": "DAAD",
            "type": "Internship",
            "degree_levels": "Undergrad|Master's",
            "subjects": "Biology|Chemistry|Physics|Engineering",
            "sub_discipline": "Research internship",
            "scope": "International",
            "mode": "Onsite",
            "country": "Germany",
            "region": "Europe",
            "city": "Bonn",
            "latitude": "50.7374",
            "longitude": "7.0982",
            "location_precision": "city",
            "deadline_date": "2026-11-30",
            "deadline_cycle": "Usually Oct-Nov",
            "deadline_status": "upcoming",
            "timeline": "8-12 weeks (May-Aug)",
            "application_start": "2026-10-15",
            "stipend": "EUR 934+/month",
            "funding_details": "Monthly stipend + insurance + travel allowance",
            "eligibility": "Undergrad/Master's STEM students from eligible countries",
            "prof_acceptance_required": "no",
            "sop_required": "yes",
            "lor_required": "yes",
            "cgpa_cutoff": "None stated",
            "positions": "300+",
            "description": "Paid summer research internships across German universities.",
            "url": "https://www.daad.de/rise/en/",
            "source": "curated_seed",
            "manual_override": "true",
            "http_status": "ok",
            "last_verified": "2026-12-26",
            "notes": "",
        }
    )
    row["id"] = schema.generate_id(row["title"], row["url"], row["institute"])
    row.update(overrides)
    return row


class SchemaConstantsTest(unittest.TestCase):
    def test_exact_column_count_and_uniqueness(self) -> None:
        self.assertEqual(len(schema.COLUMNS), 35)
        self.assertEqual(len(set(schema.COLUMNS)), 35)

    def test_required_fields_are_in_columns(self) -> None:
        for field in schema.REQUIRED_FIELDS:
            self.assertIn(field, schema.COLUMNS)


class UrlAndIdTest(unittest.TestCase):
    def test_normalize_url_strips_tracking_and_sorts_query(self) -> None:
        raw = "  HTTPS://Example.ORG:443/path//to/?utm_source=x&b=2&fbclid=1&a=1#frag "
        self.assertEqual(
            schema.normalize_url(raw),
            "https://example.org/path/to?a=1&b=2",
        )

    def test_normalize_url_strips_root_slash_and_default_http_port(self) -> None:
        self.assertEqual(schema.normalize_url("http://example.com:80/"), "http://example.com")

    def test_url_match_key_ignores_scheme_and_www(self) -> None:
        k1 = schema.url_match_key("https://www.daad.de/rise/?utm_medium=email")
        k2 = schema.url_match_key("http://daad.de/rise/")
        self.assertEqual(k1, k2)
        self.assertEqual(k1, "daad.de/rise")

    def test_is_valid_url(self) -> None:
        self.assertTrue(schema.is_valid_url("https://www.nsfgrfp.org"))
        self.assertTrue(schema.is_valid_url("http://surge.iitk.ac.in/"))
        self.assertFalse(schema.is_valid_url("ftp://example.com/file"))
        self.assertFalse(schema.is_valid_url("not a url"))
        self.assertFalse(schema.is_valid_url("https://example.com/has space"))
        self.assertFalse(schema.is_valid_url("https://justhostname"))
        self.assertFalse(schema.is_valid_url("https://example.com:badport/"))
        self.assertFalse(schema.is_valid_url(""))

    def test_generate_id_deterministic_and_url_normalized(self) -> None:
        id1 = schema.generate_id(
            "CERN Summer Student Programme",
            "https://www.careers.cern/summer-student-programme/?utm_source=nl",
        )
        id2 = schema.generate_id(
            "CERN  Summer Student Programme",
            "http://careers.cern/summer-student-programme",
        )
        self.assertEqual(id1, id2)
        self.assertRegex(id1, r"^[a-z0-9]+(?:-[a-z0-9]+)*-[0-9a-f]{8}$")

    def test_generate_id_distinguishes_same_portal_different_titles(self) -> None:
        id1 = schema.generate_id("Program Alpha", "https://portal.org/catalog")
        id2 = schema.generate_id("Program Beta", "https://portal.org/catalog")
        self.assertNotEqual(id1, id2)

    def test_generate_id_falls_back_to_institute_without_url(self) -> None:
        id1 = schema.generate_id("My Program", "", "IISc Bangalore")
        id2 = schema.generate_id("My Program", "", "IIT Bombay")
        self.assertNotEqual(id1, id2)


class ValidationTest(unittest.TestCase):
    def test_valid_row_passes(self) -> None:
        self.assertEqual(schema.validate_row(_sample_row()), [])

    def test_missing_required_fields_fail(self) -> None:
        row = _sample_row(id="", title="", type="", url="", source="", manual_override="")
        errors = schema.validate_row(row)
        self.assertEqual(len(errors), 6)

    def test_bad_id_format_fails(self) -> None:
        errors = schema.validate_row(_sample_row(id="Bad_ID"))
        self.assertTrue(any("invalid id" in e for e in errors))

    def test_bad_enums_and_multi_values_fail(self) -> None:
        row = _sample_row(
            type="Fellowships",
            scope="Regional",
            mode="Remote",
            degree_levels="Undergrad|Wizard|Undergrad",
            subjects="Physics|Astrology|",
            deadline_status="maybe",
            sop_required="probably",
            manual_override="yes",
            http_status="404",
        )
        errors = schema.validate_row(row)
        self.assertTrue(any("'type'" in e for e in errors))
        self.assertTrue(any("'scope'" in e for e in errors))
        self.assertTrue(any("'mode'" in e for e in errors))
        self.assertTrue(any("duplicate token" in e for e in errors))
        self.assertTrue(any("'Wizard'" in e for e in errors))
        self.assertTrue(any("empty token" in e for e in errors))
        self.assertTrue(any("'Astrology'" in e for e in errors))
        self.assertTrue(any("'deadline_status'" in e for e in errors))
        self.assertTrue(any("'sop_required'" in e for e in errors))
        self.assertTrue(any("'manual_override'" in e for e in errors))
        self.assertTrue(any("'http_status'" in e for e in errors))

    def test_date_validation(self) -> None:
        self.assertTrue(schema.is_valid_iso_date("2026-12-31"))
        self.assertFalse(schema.is_valid_iso_date("2026-02-30"))
        self.assertFalse(schema.is_valid_iso_date("30/11/2026"))
        errors = schema.validate_row(_sample_row(deadline_date="Nov 30, 2026"))
        self.assertTrue(any("deadline_date" in e for e in errors))

    def test_coordinate_pairing_and_bounds(self) -> None:
        self.assertTrue(
            any(
                "both be provided" in e
                for e in schema.validate_row(_sample_row(latitude="12.97", longitude=""))
            )
        )
        self.assertTrue(
            any(
                "out of range" in e
                for e in schema.validate_row(_sample_row(latitude="91.0", longitude="0.0"))
            )
        )
        self.assertTrue(
            any(
                "out of range" in e
                for e in schema.validate_row(_sample_row(latitude="0.0", longitude="-181.0"))
            )
        )
        self.assertEqual(
            schema.validate_row(_sample_row(latitude="", longitude="", location_precision="global")),
            [],
        )

    def test_unexpected_and_missing_columns(self) -> None:
        row = _sample_row()
        row["extra_col"] = "boom"
        del row["notes"]
        errors = schema.validate_row(row)
        self.assertTrue(any("unexpected column" in e for e in errors))
        self.assertTrue(any("missing column" in e for e in errors))

    def test_duplicate_ids_detected_in_dataset(self) -> None:
        r1 = _sample_row()
        r2 = _sample_row(title="Another Entry With Same ID")
        errors = schema.validate_dataset([r1, r2])
        self.assertTrue(any("duplicate id" in e for e in errors))

    def test_multi_value_helpers(self) -> None:
        self.assertEqual(
            schema.parse_multi_value("Physics | Chemistry|Physics| "),
            ["Physics", "Chemistry"],
        )
        self.assertEqual(
            schema.format_multi_value(["Biology", " Biology ", "", "Physics"]),
            "Biology|Physics",
        )


class CsvRoundTripAndCliTest(unittest.TestCase):
    def test_csv_round_trip_preserves_utf8_quotes_and_commas(self) -> None:
        row = _sample_row(
            title='Program "Alpha", 2027',
            stipend="€1,200/month — ₹100,000 approx.",
            description="Line 1\nLine 2, with \"quotes\"",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "opportunities.csv"
            schema.write_opportunities_csv(path, [row])
            loaded = schema.read_opportunities_csv(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["title"], row["title"])
            self.assertEqual(loaded[0]["stipend"], row["stipend"])
            self.assertEqual(loaded[0]["description"], row["description"])
            self.assertEqual(schema.validate_dataset(loaded), [])

            # CLI smoke test on valid CSV
            ok_proc = subprocess.run(
                [sys.executable, "-m", "pipeline.schema", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok_proc.returncode, 0)
            self.assertIn("VALID: 1 row(s)", ok_proc.stdout)

    def test_write_refuses_invalid_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            with self.assertRaises(ValueError):
                schema.write_opportunities_csv(path, [_sample_row(url="bad-url")])
            self.assertFalse(path.exists())

    def test_read_rejects_wrong_header_and_cli_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong.csv"
            path.write_text("id,title\nabc,Test\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                schema.read_opportunities_csv(path)
            bad_proc = subprocess.run(
                [sys.executable, "-m", "pipeline.schema", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad_proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()
