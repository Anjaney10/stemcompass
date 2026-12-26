"""Integration tests for pipeline.migrate_legacy."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline import migrate_legacy, schema


class MigrateLegacyTest(unittest.TestCase):
    def test_full_offline_migration_is_schema_valid_and_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            curated_out = Path(tmp) / "curated_seeds.csv"
            opp_out = Path(tmp) / "opportunities.csv"
            stats = migrate_legacy.run_migration(
                curated_seeds_csv=curated_out,
                output_csv=opp_out,
                allow_network=False,
                reference_date=date(2026, 12, 26),
            )

            self.assertEqual(stats.raw_rows, 101)
            # Rows 52, 65, 66 have missing/non-URL values.
            self.assertEqual(len(stats.skipped_invalid_url), 3)
            # 4 obvious URL duplicates (Kupcinet-Getz, SURGE, SURP CUHK, Amgen Asia).
            self.assertEqual(len(stats.merged_duplicates), 4)
            self.assertEqual(stats.migrated_legacy, 94)
            self.assertEqual(stats.curated_seeds, 5)
            self.assertEqual(stats.total_output, 99)
            self.assertEqual(stats.missing_location_count, 0)

            rows = schema.read_opportunities_csv(opp_out)
            self.assertEqual(schema.validate_dataset(rows), [])
            self.assertEqual(len(rows), 99)

            by_url_key = {schema.url_match_key(r["url"]): r for r in rows}

            # Doubled CEBS URL must be repaired.
            cebs_key = "cbs.ac.in/academics/summer-research-program"
            self.assertIn(cebs_key, by_url_key)
            self.assertEqual(by_url_key[cebs_key]["country"], "India")

            # Mitacs Globalink must preserve termination caveat and Canadian location.
            mitacs_key = "mitacs.ca/en/programs/globalink/globalink-research-internship"
            self.assertIn(mitacs_key, by_url_key)
            self.assertEqual(by_url_key[mitacs_key]["country"], "Canada")
            self.assertIn("Terminated for 2025", by_url_key[mitacs_key]["notes"])

            # SNBNCBS legacy scope mistake must be corrected to National/India.
            snb = by_url_key["bose.res.in"]
            self.assertEqual(snb["country"], "India")
            self.assertEqual(snb["scope"], "National")

            # Curated seed entries must have manual_override=true and source=curated_seed.
            cern = by_url_key["careers.cern/summer-student-programme"]
            self.assertEqual(cern["source"], "curated_seed")
            self.assertEqual(cern["manual_override"], "true")

            # Multi-country / global entries must leave lat/lon blank with precision='global'.
            fulbright = by_url_key["fulbrightprogram.org"]
            self.assertEqual(fulbright["location_precision"], "global")
            self.assertEqual(fulbright["latitude"], "")


if __name__ == "__main__":
    unittest.main()
