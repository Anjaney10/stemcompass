"""Unit tests for pipeline.issue_to_pr."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline import issue_to_pr, schema
from pipeline.geocoder import OfflineGeocoder

VALID_SUBMIT_BODY = """### Opportunity Title

Perimeter Institute PSI Fellowship

### Institute / Organization

Perimeter Institute

### Official URL

https://perimeterinstitute.ca/psi-program

### Opportunity Type

Fellowship

### Degree Levels

- [x] Master's
- [ ] PhD

### STEM Subjects

- [X] Physics
- [x] Mathematics
- [ ] Biology

### Scope

Global

### Mode

Onsite

### Country

Canada

### City

Waterloo

### Deadline Date

2027-02-01

### Deadline Cycle

Usually Jan-Feb

### Deadline Status

upcoming

### Stipend / Award

Full scholarship

### Funding Details

Tuition, lodging, meals, travel

### Eligibility

Strong undergraduate physics/math graduates worldwide

### Program Timeline

10 months

### SOP Required

yes

### LOR Required

yes

### Professor Acceptance Required

no

### Description

Intensive theoretical physics graduate fellowship.
"""

VALID_REPORT_BODY = """### Opportunity ID

test-prog-12345678

### Opportunity Title

Test Program

### Issue Category

Updated deadline

### Details / Correction

Deadline moved to Feb 15, 2027 according to official portal.

### Evidence URL

https://example.org/official-update
"""


class IssueToPrTest(unittest.TestCase):
    def setUp(self) -> None:
        self.geocoder = OfflineGeocoder(
            overrides_path="data/geocode_overrides.json",
            cache_path="data/geocode_cache.json",
            allow_network=False,
        )
        base = schema.empty_row()
        base.update(
            {
                "id": "test-prog-12345678",
                "title": "Test Program",
                "institute": "Example Institute",
                "type": "Internship",
                "stipend": "Keep curated stipend",
                "url": "https://example.org/test-prog",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )
        self.existing = [base]

    def test_valid_submission_appends_schema_valid_protected_row(self) -> None:
        res = issue_to_pr.apply_submission_issue(
            VALID_SUBMIT_BODY,
            self.existing,
            self.geocoder,
            issue_number="42",
            reference_date=date(2026, 12, 26),
        )
        self.assertTrue(res.ok, res.errors)
        self.assertEqual(len(res.updated_rows), 2)
        self.assertEqual(schema.validate_dataset(res.updated_rows), [])

        added = next(r for r in res.updated_rows if r["id"] == res.row_id)
        self.assertEqual(added["source"], "community_issue")
        self.assertEqual(added["manual_override"], "true")
        self.assertEqual(added["degree_levels"], "Master's")
        self.assertEqual(added["subjects"], "Physics|Mathematics")
        self.assertEqual(added["country"], "Canada")
        self.assertEqual(added["city"], "Waterloo")
        self.assertTrue(added["latitude"])
        self.assertIn("#42", added["notes"])

    def test_submission_rejects_bad_url_and_bad_enum(self) -> None:
        bad_body = VALID_SUBMIT_BODY.replace(
            "https://perimeterinstitute.ca/psi-program", "not-a-url"
        ).replace("\nFellowship\n", "\nMagicGrant\n")
        res = issue_to_pr.apply_submission_issue(bad_body, self.existing, self.geocoder)
        self.assertFalse(res.ok)
        self.assertTrue(any("Official URL" in e for e in res.errors))
        self.assertTrue(any("Opportunity Type" in e for e in res.errors))

    def test_submission_rejects_duplicate_entry(self) -> None:
        dup = VALID_SUBMIT_BODY.replace(
            "https://perimeterinstitute.ca/psi-program", "https://example.org/test-prog"
        ).replace("Perimeter Institute PSI Fellowship", "Test Program")
        res = issue_to_pr.apply_submission_issue(dup, self.existing, self.geocoder)
        self.assertFalse(res.ok)
        self.assertTrue(any("duplicate" in e.lower() for e in res.errors))

    def test_report_appends_review_note_without_clobbering_fields(self) -> None:
        res = issue_to_pr.apply_report_issue(
            VALID_REPORT_BODY,
            self.existing,
            issue_number="99",
            reference_date=date(2026, 12, 26),
        )
        self.assertTrue(res.ok, res.errors)
        row = res.updated_rows[0]
        self.assertEqual(row["stipend"], "Keep curated stipend")
        self.assertIn("[Report #99 2026-12-26 · Updated deadline]", row["notes"])
        self.assertIn("https://example.org/official-update", row["notes"])
        self.assertEqual(schema.validate_dataset(res.updated_rows), [])

    def test_report_rejects_unknown_id(self) -> None:
        bad = VALID_REPORT_BODY.replace("test-prog-12345678", "does-not-exist-00000000")
        res = issue_to_pr.apply_report_issue(bad, self.existing)
        self.assertFalse(res.ok)
        self.assertTrue(any("Unknown Opportunity ID" in e for e in res.errors))

    def test_cli_exit_codes_and_report_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            csv_path = base / "opps.csv"
            body_ok = base / "ok.md"
            body_bad = base / "bad.md"
            report_path = base / "report.md"
            schema.write_opportunities_csv(csv_path, self.existing)
            body_ok.write_text(VALID_REPORT_BODY, encoding="utf-8")
            body_bad.write_text("### Opportunity ID\n\n_No response_\n", encoding="utf-8")

            p_ok = subprocess.run(
                [
                    sys.executable, "-m", "pipeline.issue_to_pr",
                    "--kind", "report", "--body-file", str(body_ok),
                    "--csv", str(csv_path), "--issue-number", "7",
                    "--report-path", str(report_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stderr)
            self.assertIn("test-prog-12345678", report_path.read_text(encoding="utf-8"))

            p_bad = subprocess.run(
                [
                    sys.executable, "-m", "pipeline.issue_to_pr",
                    "--kind", "report", "--body-file", str(body_bad),
                    "--csv", str(csv_path), "--report-path", str(report_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p_bad.returncode, 1)
            self.assertIn("Rejected", report_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
