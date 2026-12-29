import unittest
from astra_v2.story_expansion_2000 import MECHANISMS, candidate_count, candidate_records

class ExpandedEditorialMechanismTests(unittest.TestCase):
    def test_twelve_new_causal_premises(self):
        keys = [row[0] for row in MECHANISMS]
        self.assertEqual(len(keys), 48)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(candidate_count(), 4800)
        self.assertEqual(len(candidate_records()), 4800)
        self.assertTrue({"silent-windmill", "painted-sign", "floating-seed", "mismatched-bells", "fading-mural", "night-bridge", "fog-harbor-buoy", "warm-ice-cellar", "double-harvest-bell", "dry-well-marker", "stalled-seed-drill", "frozen-postbox"} <= set(keys))

if __name__ == "__main__":
    unittest.main()
