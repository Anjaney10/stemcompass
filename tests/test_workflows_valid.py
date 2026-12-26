"""Validation tests for GitHub Issue Templates and Actions workflow YAML files."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

TEMPLATES_DIR = Path(".github/ISSUE_TEMPLATE")
WORKFLOWS_DIR = Path(".github/workflows")

_EXPECTED_TEMPLATES = ("submit_opportunity.yml", "report_outdated.yml")
_EXPECTED_WORKFLOWS = (
    "ci.yml",
    "monthly_scrape.yml",
    "weekly_link_check.yml",
    "community_issue_pr.yml",
)


def _try_yaml_load(text: str) -> object | None:
    try:
        import yaml  # type: ignore
    except ImportError:
        return None
    return yaml.safe_load(text)


class WorkflowsAndTemplatesTest(unittest.TestCase):
    def test_issue_templates_exist_and_match_schema_contract(self) -> None:
        for filename in _EXPECTED_TEMPLATES:
            path = TEMPLATES_DIR / filename
            self.assertTrue(path.exists(), f"Missing issue template: {path}")
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\t", text, f"Tabs are invalid in YAML: {path}")
            self.assertIn("name:", text)
            self.assertIn("labels:", text)
            self.assertIn("body:", text)
            parsed = _try_yaml_load(text)
            if parsed is not None:
                self.assertIsInstance(parsed, dict)
                self.assertIn("labels", parsed)

        submit_text = (TEMPLATES_DIR / "submit_opportunity.yml").read_text(encoding="utf-8")
        self.assertIn("community-submission", submit_text)
        self.assertIn("PhD Scholarship", submit_text)
        self.assertIn("Postdoc", submit_text)

        report_text = (TEMPLATES_DIR / "report_outdated.yml").read_text(encoding="utf-8")
        self.assertIn("outdated-report", report_text)
        self.assertIn("id: opp_id", report_text)
        self.assertIn("id: opp_title", report_text)
        self.assertIn("id: evidence_url", report_text)

    def test_workflows_exist_are_safe_and_reference_valid_modules(self) -> None:
        for filename in _EXPECTED_WORKFLOWS:
            path = WORKFLOWS_DIR / filename
            self.assertTrue(path.exists(), f"Missing workflow: {path}")
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\t", text, f"Tabs are invalid in YAML: {path}")
            for required_key in ("name:", "on:", "permissions:", "jobs:"):
                self.assertIn(required_key, text, f"{path} missing '{required_key}'")
            # Never auto-push directly to main.
            self.assertNotRegex(text, r"git\s+push\b")
            # Never interpolate untrusted issue body directly in shell run blocks.
            run_lines = [line for line in text.splitlines() if "github.event.issue.body" in line]
            for line in run_lines:
                self.assertIn("ISSUE_BODY:", line, f"Untrusted issue body must pass via env: in {path}")
            # Referenced pipeline Python modules must exist on disk.
            for mod in re.findall(r"python\s+-m\s+(pipeline\.[a-z_]+)", text):
                mod_path = Path(mod.replace(".", "/") + ".py")
                self.assertTrue(mod_path.exists(), f"{path} references missing module {mod_path}")
            parsed = _try_yaml_load(text)
            if parsed is not None:
                self.assertIsInstance(parsed, dict)
                self.assertIn("jobs", parsed)
                self.assertIn("permissions", parsed)


if __name__ == "__main__":
    unittest.main()
