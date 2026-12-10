"""Protect the coherent plot-engine draft path and its publication boundary."""
import unittest

from astra_v2.plot_engine_story_supply import plot_engine_proposal
from astra_v2.publication_quality import publication_rejection


class PlotEngineStorySupplyTests(unittest.TestCase):
    def test_each_engine_produces_a_complete_causal_four_beat_draft(self):
        samples = [plot_engine_proposal(index * 4) for index in range(32)]
        self.assertEqual(len({item["plot_engine_id"] for item in samples}), 32)
        for item in samples:
            with self.subTest(engine=item["plot_engine_id"]):
                self.assertEqual(len(item["story_beats"]), 4)
                self.assertEqual(
                    [beat["story_beat"] for beat in item["story_beats"]],
                    ["reveal", "build", "twist", "payoff"],
                )
                self.assertTrue(item["story_beats"][0]["speech"])
                self.assertTrue(item["story_beats"][1]["speech"])
                self.assertTrue(item["story_beats"][2]["speech"])
                self.assertTrue(item["story_beats"][3]["speech"])
                for beat in item["story_beats"]:
                    words = len(beat["speech"].split())
                    self.assertGreaterEqual(words, 36)
                    self.assertLessEqual(words, 42)
                # The full authored causal mechanism must survive word-count
                # normalization; no beat may be clipped to fit the limit.
                from astra_v2.autonomous_story_proposals import PLOT_ENGINES
                engine_index = int(item["plot_engine_id"].rsplit("-", 1)[1])
                problem, intervention, revelation, outcome = PLOT_ENGINES[engine_index]
                speeches = [beat["speech"].casefold() for beat in item["story_beats"]]
                self.assertIn(problem.casefold(), speeches[0])
                self.assertIn(intervention.casefold(), speeches[1])
                self.assertIn(revelation.casefold(), speeches[2])
                self.assertIn(outcome.casefold(), speeches[3])
                self.assertFalse(item["production_ready"])
                self.assertEqual(item["kind"], "unreviewed_causal_draft")
                self.assertEqual(publication_rejection(item), "unreviewed_causal_draft")
                self.assertTrue(item["premise_id"])
                self.assertTrue(item["outcome_id"])

    def test_generation_is_deterministic_and_rejects_invalid_indices(self):
        self.assertEqual(plot_engine_proposal(28), plot_engine_proposal(28))
        for invalid in (-1, True, 1.5, "4"):
            with self.subTest(index=invalid):
                with self.assertRaises(ValueError):
                    plot_engine_proposal(invalid)


if __name__ == "__main__":
    unittest.main()
