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

    def test_invalid_sample_size_rejected(self):
        for count in (0, 1001, True, 1.5):
            with self.assertRaises(ValueError):
                compare(count)


if __name__ == "__main__":
    unittest.main()
