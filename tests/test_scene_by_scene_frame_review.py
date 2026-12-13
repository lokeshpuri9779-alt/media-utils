import unittest

from astra_v2.scene_by_scene_frame_review import validate_midpoints


class SceneBySceneFrameReviewTests(unittest.TestCase):
    def test_accepts_ordered_midpoints_for_all_scene_beats(self):
        values = [0.5, 1.25, 2.75, 4.0]
        self.assertEqual(validate_midpoints(values, 5.0), values)

    def test_rejects_empty_or_more_than_24_scenes(self):
        with self.assertRaises(ValueError):
            validate_midpoints([], 10)
        with self.assertRaises(ValueError):
            validate_midpoints([float(i) for i in range(25)], 30)

    def test_rejects_duplicate_or_unsorted_midpoints(self):
        for values in ([1, 1], [2, 1]):
            with self.assertRaises(ValueError):
                validate_midpoints(values, 5)

    def test_rejects_out_of_range_and_nonfinite_times(self):
        for values in ([5], [-0.1], [float("nan")], [float("inf")]):
            with self.assertRaises(ValueError):
                validate_midpoints(values, 5)

    def test_rejects_invalid_duration(self):
        with self.assertRaises(ValueError):
            validate_midpoints([1], 0)


if __name__ == "__main__":
    unittest.main()
