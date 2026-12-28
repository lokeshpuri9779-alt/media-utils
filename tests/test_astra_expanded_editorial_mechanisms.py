import unittest
from astra_v2.story_expansion_2000 import MECHANISMS, candidate_count, candidate_records

class ExpandedEditorialMechanismTests(unittest.TestCase):
    def test_authored_causal_premises_and_expansion_count(self):
        keys = [row[0] for row in MECHANISMS]
        self.assertEqual(len(keys), 54)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(candidate_count(), 5400)
        self.assertEqual(len(candidate_records()), 5400)
        self.assertTrue({"silent-windmill", "painted-sign", "floating-seed", "mismatched-bells", "fading-mural", "night-bridge", "orchard-siphon", "stage-counterweight", "resonant-rope", "compass-iron", "frozen-gutter", "beacon-lens", "seed-clock", "drainage-gate", "shadow-marker", "woven-net", "warm-stone", "echo-pipe"} <= set(keys))

if __name__ == "__main__":
    unittest.main()
