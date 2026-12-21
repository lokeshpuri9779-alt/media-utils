import unittest

from astra_v2.genre_story_supply import genre_proposal
from astra_v2.genre_renderer_coverage import genre_renderer_coverage


class GenreRendererCoverageTests(unittest.TestCase):
    def test_reports_all_genres_without_approving_candidates(self):
        stories = [genre_proposal(i) for i in range(64)]
        report = genre_renderer_coverage(stories)
        self.assertEqual(report["status"], "diagnostic_only")
        self.assertFalse(report["publication_approval"])
        self.assertFalse(report["candidate_mutation"])
        self.assertEqual(set(report["genres"]), {story["genre"] for story in stories})
        self.assertTrue(all(row["stories"] == 8 for row in report["genres"].values()))
        self.assertTrue(all(row["unreviewed_stories"] == 8 for row in report["genres"].values()))
        self.assertTrue(all(not story["production_ready"] for story in stories))

    def test_counts_visual_labels_without_calling_non_props_unsupported(self):
        stories = [genre_proposal(0)]
        report = genre_renderer_coverage(stories)
        row = next(iter(report["genres"].values()))
        self.assertEqual(row["beats"], 4)
        self.assertEqual(
            row["faithful_prop_labels"] + row["generic_prop_labels"] + row["non_prop_visual_labels"],
            row["beats"],
        )
        self.assertGreaterEqual(
            row["prop_registry_overlap_rate"], row["faithful_prop_label_rate"]
        )

    def test_handles_missing_or_malformed_story_beats(self):
        report = genre_renderer_coverage([
            {"genre": "test", "kind": "unreviewed_causal_draft", "story_beats": "bad"}
        ])
        self.assertEqual(report["genres"]["test"]["stories"], 1)
        self.assertEqual(report["genres"]["test"]["beats"], 0)
        self.assertEqual(report["genres"]["test"]["faithful_prop_label_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
