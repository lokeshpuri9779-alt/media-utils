import unittest

from astra_v2.plot_engine_novelty_benchmark import compare


class PlotEngineNoveltyBenchmarkTests(unittest.TestCase):
    def test_comparison_is_sequential_bounded_and_read_only(self):
        result = compare(48)
        self.assertEqual(set(result["paths"]), {"plot_engine", "mystery", "mixed"})
        for stats in result["paths"].values():
            self.assertEqual(stats["attempted"], 48)
            self.assertEqual(stats["accepted"] + stats["rejected"], 48)
            self.assertEqual(stats["publication_approved"], 0)
            self.assertFalse(stats["history_mutated"])

    def test_plot_engine_metrics_exclude_other_generator_metadata(self):
        result = compare(240)["paths"]
        mystery = result["mystery"]
        plot_engine = result["plot_engine"]
        mixed = result["mixed"]
        self.assertEqual(mystery["unique_plot_engine_mechanisms"], 0)
        self.assertEqual(mystery["unique_plot_engine_premises"], 0)
        self.assertEqual(mystery["unique_plot_engine_outcomes"], 0)
        self.assertEqual(plot_engine["unique_plot_engine_mechanisms"], 16)
        self.assertEqual(
            plot_engine["unique_candidate_premises"],
            plot_engine["unique_plot_engine_premises"],
        )
        self.assertGreaterEqual(
            mixed["unique_candidate_premises"],
            mixed["unique_plot_engine_premises"],
        )

    def test_invalid_sample_size_rejected(self):
        for count in (0, 1001, True, 1.5):
            with self.assertRaises(ValueError):
                compare(count)


if __name__ == "__main__":
    unittest.main()
