import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

from astra_v2 import production_wiring as pw


def frame(w=270, h=480):
    im = Image.new("RGB", (w, h), (30, 60, 90))
    d = ImageDraw.Draw(im)
    d.ellipse((80, 120, 190, 260), fill=(240, 180, 60))
    d.rectangle((0, 380, w, h), fill=(40, 120, 60))
    return im


SHOT = {"content_id": "banyan-ep1", "headline": "He wished for gold",
        "start": 0.0, "end": 7.0}


class WiringTests(unittest.TestCase):
    def test_off_is_identity(self):
        im = frame()
        out = pw.apply_production_animation(im, SHOT, 1.0, 7.0,
                                            genre="fiction", env={})
        self.assertIs(out, im)

    def test_animation_on_changes_frame_deterministically(self):
        env = {"ASTRA_ANIMATION": "1"}
        a = pw.apply_production_animation(frame(), SHOT, 2.0, 7.0,
                                          genre="fiction", env=env)
        b = pw.apply_production_animation(frame(), SHOT, 2.0, 7.0,
                                          genre="fiction", env=env)
        self.assertEqual(a.size, (270, 480))
        self.assertEqual(hashlib.sha256(a.tobytes()).hexdigest(),
                         hashlib.sha256(b.tobytes()).hexdigest())
        self.assertNotEqual(hashlib.sha256(a.tobytes()).hexdigest(),
                            hashlib.sha256(frame().tobytes()).hexdigest())

    def test_variety_on_changes_style(self):
        out = pw.apply_production_animation(
            frame(), SHOT, 0.0, 7.0, genre="fiction",
            env={"ASTRA_VARIETY": "1"})
        self.assertEqual(out.size, (270, 480))
        self.assertNotEqual(out.tobytes(), frame().tobytes())

    def test_parallax_split_cached(self):
        pw.clear_layer_cache()
        a = pw.split_parallax_layers(frame(), bands=3)
        b = pw.split_parallax_layers(frame(), bands=3)
        self.assertIs(a, b)
        self.assertEqual(len(a), 3)
        self.assertLess(a[0].depth, a[-1].depth)

    def test_acting_off_identity_on_pastes(self):
        canvas = frame()
        sprite = Image.new("RGBA", (60, 60), (255, 0, 0, 255))
        self.assertIs(pw.apply_acting(canvas, sprite, (135, 240), env={}),
                      canvas)
        out = pw.apply_acting(canvas, sprite, (135, 240), t=0.5,
                              envelope=0.8, mouth_box=(20, 35, 40, 48),
                              env={"ASTRA_ANIMATION": "1"})
        self.assertNotEqual(out.tobytes(), canvas.tobytes())

    def test_portfolio_off_identity_order(self):
        stories = [{"title": "a"}, {"title": "b"}]
        ordered, slot = pw.order_candidates_by_portfolio(stories, env={})
        self.assertIs(ordered, stories)
        self.assertIsNone(slot)

    def test_portfolio_on_reorders_and_tags(self):
        stories = [{"title": "plain tale", "genre": "fiction"},
                   {"title": "What if gravity stopped", "genre": "science"}]
        ordered, slot = pw.order_candidates_by_portfolio(
            [dict(s) for s in stories], history=[], seed=3,
            env={"ASTRA_PORTFOLIO": "1"})
        self.assertIsNotNone(slot)
        self.assertEqual(len(ordered), 2)
        self.assertFalse(slot["publisher_eligible"])

    def test_history_fields(self):
        fields = pw.history_fields({"style_pack": "watercolour",
                                    "pillar": "banyan_story",
                                    "hook_type": "statement",
                                    "portfolio_format": "todays_wish",
                                    "title": "x"})
        self.assertEqual(fields["style"], "watercolour")
        self.assertEqual(fields["format"], "todays_wish")
        self.assertNotIn("title", fields)

    def test_verified_history_persists_wiring_fields(self):
        from astra_v2.verified_story_history import record_confirmed
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "h.json"
            record_confirmed(path, "cid1", {
                "video_id": "v1", "confirmed_at": "2027-01-01T00:00:00Z",
                "style": "neon_night", "pillar": "what_if",
                "hook_type": "statement", "format": "short"})
            rec = json.loads(path.read_text())["stories"][0]
            self.assertEqual(rec["style"], "neon_night")
            self.assertEqual(rec["pillar"], "what_if")

    def test_studio_render_frame_off_byte_identical(self):
        # Flags off: render_frame must not consult wiring at all.
        import numpy as np
        import studio_renderer as sr
        plan = [{"start": 0.0, "end": 2.4, "duration": 2.4,
                 "voice_start": .08,
                 "audio": np.zeros(sr.RATE, dtype=np.float32),
                 "speech": "The fox and rabbit carry a gift box.",
                 "headline": "The surprise delivery", "visual": "story",
                 "story_subject": "fox", "story_cast": ("fox", "rabbit"),
                 "story_action": "carry", "director_camera": "still",
                 "creative_format": "microfiction_cinematic"}]
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ASTRA_ANIMATION", None)
            os.environ.pop("ASTRA_VARIETY", None)
            with mock.patch(
                    "astra_v2.production_wiring.apply_production_animation",
                    side_effect=AssertionError("consulted while off")):
                a = sr.render_frame(plan, 1.3, "fiction", 2.4)
                b = sr.render_frame(plan, 1.3, "fiction", 2.4)
        self.assertEqual(hashlib.sha256(a.tobytes()).hexdigest(),
                         hashlib.sha256(b.tobytes()).hexdigest())

    def test_wiring_report_not_eligible(self):
        report = pw.wiring_report(SHOT, "fiction")
        self.assertFalse(report["publisher_eligible"])
        self.assertTrue(report["camera_moves"])


if __name__ == "__main__":
    unittest.main()
