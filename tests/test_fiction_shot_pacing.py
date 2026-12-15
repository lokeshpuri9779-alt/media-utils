"""Regression checks for fixed-camera fiction rendering."""
import unittest
from studio_renderer import _micro_scene_direction, direct_story


class FictionShotPacingTests(unittest.TestCase):
    def setUp(self):
        self.shot = {
            "headline": "The last tree",
            "speech": "The city forgot how to grow.",
            "visual": "forest",
            "story_beat": "discovery",
            "director_asset": "illustration",
        }

    def test_fiction_camera_and_layout_remain_static(self):
        first, micro_a = _micro_scene_direction(self.shot, 0.25, "fiction")
        second, micro_b = _micro_scene_direction(self.shot, 1.25, "fiction")
        self.assertIs(first, self.shot)
        self.assertIs(second, self.shot)
        self.assertIsNone(micro_a)
        self.assertIsNone(micro_b)
        self.assertEqual(first["headline"], second["headline"])

    def test_fiction_director_never_assigns_camera_or_motion_moves(self):
        plan = direct_story({
            "genre": "fiction",
            "title": "The Fox and the Last Tree",
            "topic": "The Fox and the Last Tree",
        }, [
            {**self.shot, "story_beat": "reveal"},
            {**self.shot, "headline": "A new leaf", "story_beat": "payoff"},
        ])
        self.assertEqual(len(plan), 2)
        for shot in plan:
            with self.subTest(beat=shot["story_beat"]):
                self.assertEqual(shot["director_camera"], "still")
                self.assertEqual(shot["director_motion"], "none")

    def test_other_genres_unchanged(self):
        shot, micro = _micro_scene_direction(self.shot, 1.2, "tech")
        self.assertIs(shot, self.shot)
        self.assertIsNone(micro)

    def test_news_remains_fast(self):
        _, micro = _micro_scene_direction(self.shot, 0.8, "current")
        self.assertEqual(micro["index"], 1)
        self.assertEqual(micro["interval"], 0.67)


if __name__ == "__main__":
    unittest.main()
