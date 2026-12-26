"""Unit tests for pipeline.merge."""

from __future__ import annotations

import unittest

from pipeline import merge, schema


def _row(title: str, url: str, source: str = "curated_seed", manual: str = "true", **kw: str) -> dict[str, str]:
    r = schema.empty_row()
    r.update(
        {
            "title": title,
            "url": url,
            "type": kw.pop("type", "Internship"),
            "source": source,
            "manual_override": manual,
        }
    )
    r.update(kw)
    r["id"] = kw.get("id") or schema.generate_id(r["title"], r["url"], r["institute"])
    return r


class MergeTest(unittest.TestCase):
    def test_protected_row_not_overwritten_by_scraper_but_reports_proposal(self) -> None:
        existing = _row(
            "CERN Summer Student Programme",
            "https://careers.cern/summer-student-programme",
            source="curated_seed",
            manual="true",
            stipend="Paid daily allowance",
            deadline_cycle="Usually Jan",
            http_status="unchecked",
            last_verified="",
        )
        incoming = _row(
            "CERN Summer Student Programme",
            "https://www.careers.cern/summer-student-programme/?utm_source=bot",
            source="example_scraper",
            manual="false",
            stipend="CHF 90/day",
            deadline_cycle="Usually Feb",
            http_status="ok",
            last_verified="2026-12-26",
        )
        merged, report = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(len(merged), 1)
        row = merged[0]
        self.assertEqual(row["id"], existing["id"])
        self.assertEqual(row["stipend"], "Paid daily allowance")
        self.assertEqual(row["deadline_cycle"], "Usually Jan")
        self.assertEqual(row["http_status"], "ok")
        self.assertEqual(row["last_verified"], "2026-12-26")
        self.assertEqual(len(report.proposed_updates), 1)
        self.assertIn("stipend", report.proposed_updates[0].diffs)
        self.assertIn("Proposed Updates", report.to_markdown())

    def test_legacy_notion_source_is_also_protected(self) -> None:
        existing = _row(
            "IST Austria ISTernship",
            "https://phd.pages.ist.ac.at/isternship/",
            source="legacy_notion",
            manual="false",
            stipend="Scholarships available",
        )
        incoming = _row(
            "IST Austria ISTernship",
            "https://phd.pages.ist.ac.at/isternship/",
            source="external_feed",
            manual="false",
            stipend="Overwritten?",
        )
        merged, report = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(merged[0]["stipend"], "Scholarships available")
        self.assertEqual(len(report.protected_skipped), 1)

    def test_scraper_row_updates_volatile_fields_and_fills_blanks(self) -> None:
        existing = _row(
            "Example Lab Internship",
            "https://lab.example.org/intern",
            source="feed_a",
            manual="false",
            stipend="$1000",
            city="",
        )
        incoming = _row(
            "Example Lab Internship",
            "https://lab.example.org/intern",
            source="feed_b",
            manual="false",
            stipend="$1500",
            city="Boston",
            deadline_date="2027-02-01",
        )
        merged, report = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["stipend"], "$1500")
        self.assertEqual(merged[0]["city"], "Boston")
        self.assertEqual(merged[0]["deadline_date"], "2027-02-01")
        self.assertEqual(merged[0]["id"], existing["id"])
        self.assertEqual(len(report.updated), 1)

    def test_distinct_programs_sharing_portal_url_stay_separate(self) -> None:
        r1 = _row("Short Term Courses", "https://nitrkl.ac.in/internship", type="Course")
        r2 = _row("Summer Internship", "https://nitrkl.ac.in/internship", type="Internship")
        merged, report = merge.merge_opportunities([r1], [r2])
        self.assertEqual(len(merged), 2)
        self.assertEqual(len(report.added), 1)

    def test_dedup_by_title_and_institute_when_url_changes(self) -> None:
        existing = _row(
            "GSoC",
            "https://summerofcode.withgoogle.com/2026",
            source="feed_a",
            manual="false",
            institute="Google",
        )
        incoming = _row(
            "GSoC",
            "https://summerofcode.withgoogle.com/2027",
            source="feed_b",
            manual="false",
            institute="Google",
            description="Open source coding program",
        )
        merged, _ = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["description"], "Open source coding program")

    def test_older_last_verified_does_not_regress_status(self) -> None:
        existing = _row(
            "Test Prog",
            "https://example.org/p",
            source="curated_seed",
            manual="true",
            http_status="ok",
            last_verified="2026-12-26",
        )
        incoming = _row(
            "Test Prog",
            "https://example.org/p",
            source="scraper",
            manual="false",
            http_status="network_error",
            last_verified="2026-12-01",
        )
        merged, _ = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(merged[0]["http_status"], "ok")
        self.assertEqual(merged[0]["last_verified"], "2026-12-26")

    def test_curated_update_wins_and_preserves_existing_id(self) -> None:
        existing = _row(
            "DAAD RISE",
            "https://www.daad.de/rise",
            source="curated_seed",
            manual="true",
            stipend="EUR 934",
        )
        incoming = _row(
            "DAAD RISE Germany Research Internships",
            "https://www.daad.de/rise",
            source="curated_seed",
            manual="true",
            stipend="EUR 992",
        )
        merged, report = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["id"], existing["id"])
        self.assertEqual(merged[0]["stipend"], "EUR 992")
        self.assertEqual(len(report.updated), 1)

    def test_subpage_url_dedup_on_same_institute_host_only(self) -> None:
        existing = _row(
            "CalTech SURF",
            "https://sfp.caltech.edu/undergraduate-research/programs/surf",
            source="legacy_notion",
            manual="false",
        )
        incoming = _row(
            "CalTech SURF Program",
            "https://sfp.caltech.edu/undergraduate-research/programs/surf/application_information",
            source="zapply_research",
            manual="false",
        )
        merged, report = merge.merge_opportunities([existing], [incoming])
        self.assertEqual(len(merged), 1)
        self.assertEqual(len(report.protected_skipped), 1)
        self.assertEqual(len(report.proposed_updates), 1)

        # Distinct ATS roles on greenhouse.io must NEVER collapse.
        gh1 = _row(
            "Quantum Research Intern",
            "https://job-boards.greenhouse.io/company/jobs/1",
            source="simplify_research",
            manual="false",
        )
        gh2 = _row(
            "Quantum Research Intern Europe",
            "https://job-boards.greenhouse.io/company/jobs/2",
            source="simplify_research",
            manual="false",
        )
        merged_gh, _ = merge.merge_opportunities([gh1], [gh2])
        self.assertEqual(len(merged_gh), 2)


if __name__ == "__main__":
    unittest.main()
