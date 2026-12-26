"""Unit tests for pipeline.link_checker."""

from __future__ import annotations

import unittest
from datetime import date

from pipeline import link_checker, schema


class LinkCheckerTest(unittest.TestCase):
    def test_classify_response_variants(self) -> None:
        self.assertEqual(link_checker.classify_response("https://a.org/p", 200, "https://a.org/p"), "ok")
        self.assertEqual(
            link_checker.classify_response("https://www.a.org/p/", 200, "http://a.org/p"),
            "ok",
        )
        self.assertEqual(
            link_checker.classify_response("https://a.org/old", 200, "https://a.org/new"),
            "redirect",
        )
        self.assertEqual(link_checker.classify_response("https://a.org/x", 404), "broken_404")
        self.assertEqual(link_checker.classify_response("https://a.org/x", 410), "broken_404")
        self.assertEqual(link_checker.classify_response("https://a.org/x", 403), "blocked_or_gated")
        self.assertEqual(link_checker.classify_response("https://a.org/x", 429), "blocked_or_gated")
        self.assertEqual(link_checker.classify_response("https://a.org/x", 401), "blocked_or_gated")
        self.assertEqual(link_checker.classify_response("https://a.org/x", 500), "broken_other")
        self.assertEqual(link_checker.classify_response("https://a.org/x", None, error="timeout"), "network_error")

    def test_head_fallback_to_get_on_405_and_403(self) -> None:
        methods_seen: list[str] = []

        def fake_req(url: str, method: str) -> tuple[int | None, str, str]:
            methods_seen.append(method)
            if method == "HEAD":
                return (405, url, "Method Not Allowed")
            return (200, url, "")

        res = link_checker.check_url("https://example.edu/prog", requester=fake_req)
        self.assertEqual(res.status, "ok")
        self.assertEqual(methods_seen, ["HEAD", "GET"])

    def test_apply_link_checks_updates_only_status_and_last_verified(self) -> None:
        r_ok = schema.empty_row()
        r_ok.update(
            {
                "id": schema.generate_id("OK Prog", "https://ok.org"),
                "title": "OK Prog",
                "type": "Internship",
                "url": "https://ok.org",
                "source": "curated_seed",
                "manual_override": "true",
                "stipend": "Keep me",
            }
        )
        r_404 = schema.empty_row()
        r_404.update(
            {
                "id": schema.generate_id("Dead Prog", "https://dead.org"),
                "title": "Dead Prog",
                "type": "Internship",
                "url": "https://dead.org",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )
        r_403 = schema.empty_row()
        r_403.update(
            {
                "id": schema.generate_id("Gated Prog", "https://gated.org"),
                "title": "Gated Prog",
                "type": "Internship",
                "url": "https://gated.org",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )

        def fake_req(url: str, method: str) -> tuple[int | None, str, str]:
            _ = method
            if "dead.org" in url:
                return (404, url, "Not Found")
            if "gated.org" in url:
                return (403, url, "Forbidden")
            return (200, url, "")

        updated, report = link_checker.apply_link_checks(
            [r_ok, r_404, r_403],
            max_workers=2,
            reference_date=date(2026, 12, 26),
            requester=fake_req,
        )
        self.assertEqual(report.checked, 3)
        self.assertEqual(report.changed, 3)
        self.assertEqual(updated[0]["http_status"], "ok")
        self.assertEqual(updated[0]["stipend"], "Keep me")
        self.assertEqual(updated[0]["last_verified"], "2026-12-26")
        self.assertEqual(updated[1]["http_status"], "broken_404")
        self.assertEqual(updated[2]["http_status"], "blocked_or_gated")
        self.assertEqual(len(report.broken_ids), 1)
        self.assertEqual(len(report.blocked_ids), 1)
        self.assertIn("Broken Links", report.to_markdown())
        self.assertEqual(schema.validate_dataset(updated), [])


if __name__ == "__main__":
    unittest.main()
