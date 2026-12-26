"""Unit tests for pipeline.normalize."""

from __future__ import annotations

import unittest
from datetime import date

from pipeline import normalize


class NormalizeTest(unittest.TestCase):
    def test_repair_url_fixes_doubled_prefix_and_rejects_prose(self) -> None:
        self.assertEqual(
            normalize.repair_url("https://www.cbs.ac.in/https://www.cbs.ac.in/academics/summer-research-program"),
            "https://www.cbs.ac.in/academics/summer-research-program",
        )
        self.assertEqual(normalize.repair_url("Website of 2021 only present"), "")
        self.assertEqual(normalize.repair_url(""), "")

    def test_normalize_type_variants_and_inference(self) -> None:
        self.assertEqual(normalize.normalize_type("Training programme/School"), "Training/School")
        self.assertEqual(normalize.normalize_type("Training + Internship"), "Training/School")
        self.assertEqual(normalize.normalize_type("project"), "Research Program")
        self.assertEqual(normalize.normalize_type("Course"), "Course")
        self.assertEqual(normalize.normalize_type("", "Google PhD Fellowship"), "Fellowship")
        self.assertEqual(normalize.normalize_type("", "Visiting student programme"), "Internship")

    def test_normalize_subjects_messy_strings(self) -> None:
        self.assertEqual(
            normalize.normalize_subjects("Biology Chemistry Computer science ECS Maths Physics Arts"),
            "Biology|Chemistry|Physics|Mathematics|Computer Science|Electrical/ECE",
        )
        self.assertEqual(
            normalize.normalize_subjects("Gravitation Wave Instrumentation Mechanical"),
            "Physics|Engineering",
        )
        self.assertEqual(normalize.normalize_subjects("nonspecific"), "Interdisciplinary")
        self.assertEqual(normalize.normalize_subjects("Not explicitly mentioned"), "")

    def test_normalize_degree_levels(self) -> None:
        self.assertEqual(
            normalize.normalize_degree_levels("3rd Year 4th year 5th year Master students"),
            "Undergrad|Master's",
        )
        self.assertEqual(
            normalize.normalize_degree_levels("", "PhD and Postdoc researchers in AI"),
            "PhD|Postdoc",
        )
        self.assertEqual(normalize.normalize_degree_levels("Not mentioned"), "")

    def test_normalize_tristate_real_legacy_phrases(self) -> None:
        self.assertEqual(normalize.normalize_tristate("2 LORs"), "yes")
        self.assertEqual(normalize.normalize_tristate("Project Proposal"), "yes")
        self.assertEqual(
            normalize.normalize_tristate(
                "You do not need to contact the professor(s) of the research group during the application phase."
            ),
            "no",
        )
        self.assertEqual(
            normalize.normalize_tristate(
                "The applicant must search independently for a German professor/guide"
            ),
            "yes",
        )
        self.assertEqual(normalize.normalize_tristate("Optional"), "varies")
        self.assertEqual(normalize.normalize_tristate("Not mentoned"), "unknown")

    def test_normalize_mode_and_region(self) -> None:
        self.assertEqual(normalize.normalize_mode("Offline"), "Onsite")
        self.assertEqual(normalize.normalize_mode("online"), "Online")
        self.assertEqual(normalize.normalize_mode("Both - Online and Offline"), "Hybrid")
        self.assertEqual(normalize.normalize_mode("Not updated"), "")
        self.assertEqual(normalize.normalize_region("India"), "Asia")
        self.assertEqual(normalize.normalize_region("Israel"), "Middle East")
        self.assertEqual(normalize.normalize_region("Australia"), "Oceania")

    def test_parse_deadline_cases(self) -> None:
        ref = date(2026, 12, 26)
        self.assertEqual(
            normalize.parse_deadline("2022/02/15", reference_date=ref),
            ("", "Usually Feb (last recorded 2022-02-15)", "recurring_estimate"),
        )
        self.assertEqual(
            normalize.parse_deadline("2027-01-31", reference_date=ref),
            ("2027-01-31", "Usually Jan", "upcoming"),
        )
        self.assertEqual(
            normalize.parse_deadline("2026-11-30", reference_date=ref),
            ("2026-11-30", "Usually Nov", "closed"),
        )
        self.assertEqual(
            normalize.parse_deadline("none, applications taken throughout the year", reference_date=ref),
            ("", "Rolling", "rolling"),
        )
        self.assertEqual(
            normalize.parse_deadline("2022/10/31 and 2022/03/31", reference_date=ref),
            ("", "Multiple cycles (Mar/Oct)", "recurring_estimate"),
        )
        self.assertEqual(
            normalize.parse_deadline("Typically March", reference_date=ref),
            ("", "Usually Mar", "recurring_estimate"),
        )
        self.assertEqual(
            normalize.parse_deadline("Terminated for 2025", reference_date=ref),
            ("", "Terminated for 2025", "unknown"),
        )
        self.assertEqual(
            normalize.parse_deadline("Not updated at the time of compilation", reference_date=ref),
            ("", "", "unknown"),
        )


if __name__ == "__main__":
    unittest.main()
