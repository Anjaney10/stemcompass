"""Unit tests for src.map_utils."""

from __future__ import annotations

import math
import unittest

from pipeline import schema
from src import data_loader, map_utils


def _pt(idx: int, lat: str, lon: str, country: str = "USA", otype: str = "Internship", prec: str = "city") -> dict:
    raw = schema.empty_row()
    raw.update(
        {
            "id": f"prog-{idx}-0000000{idx % 10}",
            "title": f"Program {idx}",
            "type": otype,
            "country": country,
            "latitude": lat,
            "longitude": lon,
            "location_precision": prec,
            "url": f"https://example.org/{idx}",
        }
    )
    return data_loader.enrich_record(raw)


class MapUtilsTest(unittest.TestCase):
    def test_deterministic_jitter_same_id_and_bounded(self) -> None:
        p1 = map_utils.deterministic_jitter(37.7749, -122.4194, "abc-12345678", radius_deg=0.08, rank=1, group_size=5)
        p2 = map_utils.deterministic_jitter(37.7749, -122.4194, "abc-12345678", radius_deg=0.08, rank=1, group_size=5)
        self.assertEqual(p1, p2)
        dlat = abs(p1[0] - 37.7749)
        self.assertLessEqual(dlat, 0.081)
        # Singleton stays unshifted.
        self.assertEqual(
            map_utils.deterministic_jitter(10.0, 20.0, "solo-00000001", rank=0, group_size=1),
            (10.0, 20.0),
        )

    def test_prepare_map_points_jitters_only_colocated_and_skips_global(self) -> None:
        records = [
            _pt(1, "19.1334", "72.9133", "India"),
            _pt(2, "19.1334", "72.9133", "India"),
            _pt(3, "46.2330", "6.0557", "Switzerland"),
            _pt(4, "", "", "Global", prec="global"),
        ]
        points = map_utils.prepare_map_points(records, cluster=False, apply_jitter=True)
        self.assertEqual(len(points), 3)
        by_id = {p["id"]: p for p in points}
        # Two Mumbai points must no longer sit on identical coordinates.
        p1, p2 = by_id["prog-1-00000001"], by_id["prog-2-00000002"]
        self.assertNotEqual((p1["plot_lat"], p1["plot_lon"]), (p2["plot_lat"], p2["plot_lon"]))
        # Singleton CERN stays exact.
        p3 = by_id["prog-3-00000003"]
        self.assertTrue(math.isclose(p3["plot_lat"], 46.2330))
        self.assertTrue(math.isclose(p3["plot_lon"], 6.0557))
        # Original record untouched.
        self.assertNotIn("plot_lat", records[0])

    def test_clustering_preserves_total_count(self) -> None:
        records = [
            _pt(1, "19.13", "72.91", "India"),
            _pt(2, "18.55", "73.82", "India"),
            _pt(3, "46.23", "6.05", "Switzerland"),
        ]
        clusters = map_utils.prepare_map_points(records, cluster=True, cluster_grid_deg=4.0)
        self.assertEqual(sum(c["count"] for c in clusters), 3)
        self.assertEqual(len(clusters), 2)


if __name__ == "__main__":
    unittest.main()
