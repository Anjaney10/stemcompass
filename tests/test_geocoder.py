"""Unit tests for pipeline.geocoder."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.geocoder import OfflineGeocoder


class GeocoderTest(unittest.TestCase):
    def _make_files(self, tmp: str, overrides: dict, cache: dict) -> tuple[Path, Path]:
        ov = Path(tmp) / "overrides.json"
        ca = Path(tmp) / "cache.json"
        ov.write_text(json.dumps(overrides), encoding="utf-8")
        ca.write_text(json.dumps(cache), encoding="utf-8")
        return ov, ca

    def test_override_takes_precedence_over_cache_and_network(self) -> None:
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            ov, ca = self._make_files(
                tmp,
                {"cern": {"lat": 46.233, "lon": 6.0557, "precision": "institute", "city": "Geneva"}},
                {"cern": {"lat": 0.0, "lon": 0.0, "precision": "city"}},
            )
            geo = OfflineGeocoder(
                ov,
                ca,
                allow_network=True,
                fetcher=lambda q: calls.append(q) or {"lat": 1.0, "lon": 1.0},
            )
            res = geo.lookup("  CERN  ")
            self.assertIsNotNone(res)
            self.assertEqual(res.source, "override")
            self.assertEqual(res.lat, 46.233)
            self.assertEqual(calls, [])

    def test_cache_hit_avoids_network(self) -> None:
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            ov, ca = self._make_files(
                tmp,
                {},
                {"mit": {"lat": 42.3601, "lon": -71.0942, "precision": "institute"}},
            )
            geo = OfflineGeocoder(
                ov,
                ca,
                allow_network=True,
                fetcher=lambda q: calls.append(q) or {"lat": 1.0, "lon": 1.0},
            )
            res = geo.lookup("MIT")
            self.assertEqual(res.source, "cache")
            self.assertEqual(calls, [])

    def test_offline_mode_returns_none_without_calling_fetcher(self) -> None:
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            ov, ca = self._make_files(tmp, {}, {})
            geo = OfflineGeocoder(
                ov,
                ca,
                allow_network=False,
                fetcher=lambda q: calls.append(q) or {"lat": 1.0, "lon": 1.0},
            )
            self.assertIsNone(geo.lookup("Unknown University"))
            self.assertEqual(calls, [])

    def test_rate_limit_and_cache_persistence(self) -> None:
        now = [100.0]
        sleeps: list[float] = []
        calls: list[str] = []

        def fake_clock() -> float:
            return now[0]

        def fake_sleep(sec: float) -> None:
            sleeps.append(round(sec, 3))
            now[0] += sec

        def fake_fetch(q: str) -> dict | None:
            calls.append(q)
            if "fail" in q:
                return None
            return {"lat": 52.52, "lon": 13.405, "precision": "city"}

        with tempfile.TemporaryDirectory() as tmp:
            ov, ca = self._make_files(tmp, {}, {})
            geo = OfflineGeocoder(
                ov,
                ca,
                allow_network=True,
                min_interval_seconds=1.0,
                fetcher=fake_fetch,
                clock=fake_clock,
                sleeper=fake_sleep,
            )
            r1 = geo.lookup("Berlin, Germany")
            now[0] += 0.25  # only 0.25s elapsed -> must sleep 0.75s
            r2 = geo.lookup("fail place")
            self.assertIsNotNone(r1)
            self.assertEqual(r1.source, "nominatim")
            self.assertIsNone(r2)
            self.assertEqual(sleeps, [0.75])
            self.assertEqual(calls, ["Berlin, Germany", "fail place"])

            geo.save_cache()
            saved = json.loads(ca.read_text(encoding="utf-8"))
            self.assertIn("berlin, germany", saved)
            self.assertNotIn("fail place", saved)


if __name__ == "__main__":
    unittest.main()
