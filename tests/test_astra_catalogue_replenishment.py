"""Tests for threshold-driven, review-only catalogue replenishment."""
import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.catalogue_replenishment import decide


class CatalogueReplenishmentTests(unittest.TestCase):
    def test_below_low_water_triggers_one_bounded_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.json"
            path.write_text(json.dumps({"structurally_sound_unreviewed_count": 4999}))
            result = decide(path)
        self.assertEqual(result["decision"], "replenish")
        self.assertEqual(result["reason"], "below_low_water_mark")
        self.assertFalse(result["publication_enabled"])
        self.assertEqual(result["production_approved"], 0)

    def test_at_low_water_tops_up_to_catalogue_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.json"
            path.write_text(json.dumps({"structurally_sound_unreviewed_count": 5000}))
            result = decide(path)
        self.assertEqual(result["decision"], "replenish")
        self.assertEqual(result["reason"], "below_target_top_up")
        self.assertEqual(result["estimated_shortfall_to_target"], 3000)
        self.assertFalse(result["publication_enabled"])
        self.assertEqual(result["production_approved"], 0)

    def test_above_low_water_still_tops_up_to_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.json"
            path.write_text(json.dumps({"structurally_sound_unreviewed_count": 6500}))
            result = decide(path)
        self.assertEqual(result["decision"], "replenish")
        self.assertEqual(result["reason"], "below_target_top_up")
        self.assertEqual(result["estimated_shortfall_to_target"], 1500)

    def test_at_target_holds_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.json"
            path.write_text(json.dumps({"structurally_sound_unreviewed_count": 8000}))
            result = decide(path)
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["reason"], "catalogue_target_reached")

    def test_missing_status_bootstraps_one_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = decide(Path(tmp) / "missing.json")
        self.assertEqual(result["decision"], "replenish")
        self.assertIsNone(result["eligible_unreviewed"])
        self.assertFalse(result["publication_enabled"])

    def test_invalid_or_ambiguous_status_fails_closed(self):
        for payload in ('{broken', '[]', '{"structurally_sound_unreviewed_count": true}',
                        '{"structurally_sound_unreviewed_count": -1}'):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "status.json"
                path.write_text(payload)
                with self.assertRaises(ValueError):
                    decide(path)

    def test_threshold_configuration_must_be_ordered(self):
        with self.assertRaises(ValueError):
            decide("missing.json", low_water=5000, target=5000)


if __name__ == "__main__":
    unittest.main()
