"""End-to-end tests for pipeline.run_pipeline CLI and orchestration."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline import run_pipeline, schema
from pipeline.geocoder import OfflineGeocoder
from pipeline.sources.base import SourceAdapter


class _FakeOkAdapter(SourceAdapter):
    name = "fake_ok"
    url = "https://example.org/feed"
    description = "Fake adapter"

    def parse(self, raw_text: str, geocoder: OfflineGeocoder, *, reference_date: date | None = None) -> list[dict[str, str]]:
        _ = (raw_text, geocoder, reference_date)
        good = schema.empty_row()
        good.update(
            {
                "id": schema.generate_id("New Valid Program", "https://example.org/new"),
                "title": "New Valid Program",
                "type": "Internship",
                "country": "Germany",
                "region": "Europe",
                "latitude": "51.1657",
                "longitude": "10.4515",
                "location_precision": "country",
                "url": "https://example.org/new",
                "source": "fake_ok",
                "manual_override": "false",
            }
        )
        bad = schema.empty_row()
        bad.update({"title": "Invalid Entry", "url": "not-a-url", "source": "fake_ok"})
        return [good, bad]


class _FakeFailAdapter(SourceAdapter):
    name = "fake_fail"
    url = "https://fail.example.org/feed"
    description = "Always fails"

    def parse(self, raw_text: str, geocoder: OfflineGeocoder, *, reference_date: date | None = None) -> list[dict[str, str]]:
        _ = (raw_text, geocoder, reference_date)
        raise ValueError("simulated outage")


class PipelineCliTest(unittest.TestCase):
    def _seed_files(self, tmp: str) -> tuple[Path, Path, Path, Path]:
        base = Path(tmp)
        csv_path = base / "opportunities.csv"
        curated_path = base / "curated_seeds.csv"
        overrides_path = base / "overrides.json"
        cache_path = base / "cache.json"
        overrides_path.write_text("{}", encoding="utf-8")
        cache_path.write_text("{}", encoding="utf-8")

        seed = schema.empty_row()
        seed.update(
            {
                "id": schema.generate_id("Seed Prog", "https://seed.example.org"),
                "title": "Seed Prog",
                "type": "PhD Scholarship",
                "url": "https://seed.example.org",
                "source": "curated_seed",
                "manual_override": "true",
            }
        )
        schema.write_opportunities_csv(curated_path, [seed])
        schema.write_opportunities_csv(csv_path, [seed])
        return csv_path, curated_path, overrides_path, cache_path

    def test_dry_run_does_not_modify_csv_and_isolates_failing_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path, curated_path, ov, ca = self._seed_files(tmp)
            before = csv_path.read_text(encoding="utf-8")

            merged, report_md = run_pipeline.run_full(
                csv_path=csv_path,
                curated_seeds_path=curated_path,
                overrides_path=ov,
                cache_path=ca,
                adapters={"fake_ok": _FakeOkAdapter(), "fake_fail": _FakeFailAdapter()},
                skip_geocode=True,
                skip_links=True,
                dry_run=True,
                reference_date=date(2026, 12, 26),
                fetcher=lambda _u: "ok",
            )
            self.assertEqual(len(merged), 2)
            self.assertEqual(schema.validate_dataset(merged), [])
            self.assertEqual(csv_path.read_text(encoding="utf-8"), before)
            self.assertIn("fake_fail", report_md)
            self.assertIn("FAILED", report_md)
            self.assertIn("1 invalid dropped", report_md)

    def test_write_mode_persists_valid_csv_and_link_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path, curated_path, ov, ca = self._seed_files(tmp)
            run_pipeline.run_full(
                csv_path=csv_path,
                curated_seeds_path=curated_path,
                overrides_path=ov,
                cache_path=ca,
                adapters={"fake_ok": _FakeOkAdapter()},
                skip_geocode=True,
                skip_links=False,
                dry_run=False,
                reference_date=date(2026, 12, 26),
                fetcher=lambda _u: "ok",
                link_requester=lambda u, _m: (200, u, ""),
            )
            loaded = schema.read_opportunities_csv(csv_path)
            self.assertEqual(len(loaded), 2)
            self.assertTrue(all(r["http_status"] == "ok" for r in loaded))
            self.assertTrue(all(r["last_verified"] == "2026-12-26" for r in loaded))

    def test_run_links_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path, _, _, _ = self._seed_files(tmp)
            updated, report_md = run_pipeline.run_links(
                csv_path=csv_path,
                dry_run=True,
                reference_date=date(2026, 12, 26),
                link_requester=lambda u, _m: (404, u, "Not Found"),
            )
            self.assertEqual(updated[0]["http_status"], "broken_404")
            self.assertIn("Broken Links", report_md)
            # File itself untouched on dry-run.
            self.assertEqual(schema.read_opportunities_csv(csv_path)[0]["http_status"], "unchecked")


if __name__ == "__main__":
    unittest.main()
