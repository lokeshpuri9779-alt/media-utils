"""Regression checks for story-directed fiction camera rendering."""
import unittest
from PIL import Image, ImageDraw
from studio_renderer import _apply_story_camera, _micro_scene_direction, direct_story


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

    def test_fiction_director_preserves_authored_camera_and_motion_choices(self):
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
                self.assertIn(shot["director_camera"], {"push", "drift", "reveal", "track"})
                self.assertIn(shot["director_motion"], {"arc", "scan", "pulse", "parallax"})

    def test_story_camera_moves_visual_stage_and_preserves_text_margins(self):
        frame = Image.new("RGB", (1080, 1920), "black")
        draw = ImageDraw.Draw(frame)
        draw.rectangle((180, 600, 390, 1050), fill="white")
        draw.rectangle((700, 720, 900, 1180), fill="red")
        shot = {"director_camera": "push", "director_layout": "center"}
        early = _apply_story_camera(frame, shot, 0.0, 2.0)
        late = _apply_story_camera(frame, shot, 1.8, 2.0)
        self.assertEqual(early.size, (1080, 1920))
        self.assertEqual(late.size, (1080, 1920))
        self.assertEqual(early.crop((0, 0, 1080, 470)).tobytes(),
                         frame.crop((0, 0, 1080, 470)).tobytes())
        self.assertEqual(late.crop((0, 1370, 1080, 1920)).tobytes(),
                         frame.crop((0, 1370, 1080, 1920)).tobytes())
        self.assertNotEqual(early.crop((0, 470, 1080, 1370)).tobytes(),
                            late.crop((0, 470, 1080, 1370)).tobytes())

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
