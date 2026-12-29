"""Single Studio story renderer: cast coverage, continuity and no fallbacks."""
import os
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageChops
from astra_errors import CreativeReject
from astra_v2.unified_story_engine import (
    cast_from_title, validate_story_shot, draw_story_frame,
)


class UnifiedEngineTests(unittest.TestCase):
    def test_raccoon_is_a_supported_story_actor(self):
        self.assertEqual(cast_from_title("The Raccoon and the Orchard Gate"), ("raccoon",))
        shot = {"speech": "The raccoon sneaks toward the orchard gate.", "story_action": "sneak"}
        frame = Image.new("RGB", (1080, 1920), (17, 22, 38))
        self.assertEqual(draw_story_frame(frame, shot, .7), "solo")
        blank = Image.new("RGB", frame.size, (17, 22, 38))
        self.assertIsNotNone(ImageChops.difference(frame, blank).getbbox())

    def test_orchard_gate_props_are_supported_and_draw_distinctly(self):
        from astra_v2.pillow_duo_scene import scene_prop, _prop
        from PIL import ImageDraw
        expected = {
            "The raccoon found the orchard gate open.": "gate",
            "He tied the latch with twine.": "latch",
            "The gust snapped the twine knot.": "twine",
            "The lower hinge was bent.": "hinge",
        }
        for speech, prop in expected.items():
            with self.subTest(prop=prop):
                self.assertEqual(scene_prop({"speech": speech}), prop)
                image = Image.new("RGB", (1080, 1920), (18, 26, 39))
                _prop(ImageDraw.Draw(image), prop, 540, 900, .7,
                      action="snap" if prop == "twine" else "idle",
                      condition="damaged" if prop == "hinge" else None)
                self.assertIsNotNone(ImageChops.difference(
                    image, Image.new("RGB", image.size, (18, 26, 39))).getbbox())

    def test_directed_nonanimal_story_is_first_class(self):
        shot = {"speech": "The city lost its gravity.", "visual": "city",
                "label": "THE CITY", "sub": "A mystery"}
        self.assertEqual(validate_story_shot(shot), "directed")
        draw = Mock()
        result = draw_story_frame(object(), shot, .25, draw_directed=draw,
                                  global_time=7.5, accent=(100, 150, 200))
        self.assertEqual(result, "directed")
        self.assertEqual(draw.call_count, 1)
        self.assertEqual(draw.call_args.args[2:], (7.5, .25, (100, 150, 200)))

    def test_directed_renderer_is_required_not_a_fallback(self):
        with self.assertRaises(CreativeReject):
            draw_story_frame(object(), {"speech": "A distant star glows."}, .2)

    def test_named_solo(self):
        shot = {"speech": "The owl repaired the clock.", "story_cast": ("owl",)}
        self.assertEqual(validate_story_shot(shot), "solo")
        with patch("astra_v2.unified_story_engine._draw_solo", return_value=True):
            self.assertEqual(draw_story_frame(object(), shot, .2), "solo")

    def test_badger_is_not_replaced_by_single_squirrel(self):
        # The 2026-11-01 published candidate narrated Bramble the badger
        # alongside Pip the squirrel, but sampled frames showed only one
        # squirrel-like puppet. The unsupported actor must fail before upload.
        for field in ("story_title", "visual_prompt", "speech"):
            shot = {"story_cast": ("squirrel",),
                    "speech": "We must cross the ravine.",
                    field: "Bramble the badger and Pip the squirrel"}
            with self.subTest(field=field):
                with self.assertRaisesRegex(
                        CreativeReject,
                        "unsupported animal actor requires verified scene artwork: badger"):
                    validate_story_shot(shot)

    def test_supported_squirrel_still_renders_without_badger(self):
        shot = {"story_title": "Pip the Squirrel",
                "visual_prompt": "Pip the squirrel watches the moon.",
                "story_cast": ("squirrel",)}
        self.assertEqual(validate_story_shot(shot), "solo")

    def test_duo_cast_stable(self):
        shot = {"speech": "The fox helped the rabbit carry a lantern.",
                "story_cast": ("fox", "rabbit")}
        self.assertEqual(validate_story_shot(shot), "duo")

    def test_three_through_eight_character_cast(self):
        cast = ("fox", "rabbit", "owl", "otter", "squirrel",
                "mouse", "dog", "cat")
        for count in range(3, 9):
            shot = {"speech": "The friends assembled.",
                    "story_cast": cast[:count]}
            with self.subTest(count=count):
                self.assertEqual(validate_story_shot(shot), "ensemble")

    def test_story_title_has_stable_character_order(self):
        self.assertEqual(cast_from_title("The Rabbit and Fox's Lantern"),
                         ("rabbit", "fox"))
        self.assertEqual(cast_from_title("A City Without Gravity"), ())

    def test_omitted_third_character_is_not_hidden(self):
        shot = {"speech": "The owl rescued the fox and rabbit.",
                "story_cast": ("fox", "rabbit")}
        with self.assertRaises(CreativeReject):
            validate_story_shot(shot)

    def test_authored_non_animal_cast_routes_only_through_verified_art_gate(self):
        shot = {
            "story_title": "The Shadow That Was Late",
            "story_cast": ("boy", "delayed shadow"),
            "speech": "His shadow kept moving five seconds after he stopped.",
            "visual_prompt": "A boy in a mustard sweatshirt stands beside his delayed shadow.",
        }
        with patch(
            "astra_v2.directed_scene_contract.directed_scene_issue",
            return_value="human_actor_not_supported_by_directed_icons",
        ), patch(
            "astra_v2.directed_scene_contract.validate_directed_scene"
        ) as verify_art:
            self.assertEqual(validate_story_shot(shot), "directed")
            verify_art.assert_called_once_with(shot)

    def test_non_animal_cast_without_scene_art_is_rejected(self):
        shot = {
            "story_cast": ("repair robot", "townspeople"),
            "speech": "The robot repairs the weather vane.",
            "visual_prompt": "A teal robot repairs a weather vane.",
        }
        with patch(
            "astra_v2.directed_scene_contract.directed_scene_issue",
            return_value="subject_icon_cannot_depict_narrated_interaction",
        ), patch(
            "astra_v2.directed_scene_contract.validate_directed_scene",
            side_effect=CreativeReject("Directed scene requires verified scene artwork"),
        ) as verify_art:
            with self.assertRaisesRegex(CreativeReject, "verified scene artwork"):
                validate_story_shot(shot)
            verify_art.assert_called_once_with(shot)

    def test_non_animal_cast_without_a_recognized_scene_issue_fails_closed(self):
        shot = {"story_cast": ("fallen stars",), "speech": "The stars glow."}
        with patch(
            "astra_v2.directed_scene_contract.directed_scene_issue",
            return_value=None,
        ):
            with self.assertRaisesRegex(CreativeReject, "unsupported cast requires verified scene artwork"):
                validate_story_shot(shot)

    def test_invalid_explicit_cast_is_never_replaced(self):
        for cast in (("fox", "rabbit", "unknown"),
                     ("fox", "fox"), ("fox",) * 9, "fox"):
            with self.subTest(cast=cast):
                with self.assertRaises(CreativeReject):
                    validate_story_shot({"speech": "They walked.",
                                         "story_cast": cast})

    def test_duo_render_failure_is_fatal(self):
        shot = {"speech": "The fox and rabbit ran.",
                "story_cast": ("fox", "rabbit")}
        with patch("astra_v2.unified_story_engine.draw_duo", return_value=False):
            with self.assertRaises(CreativeReject):
                draw_story_frame(object(), shot, .2)

    def test_ensemble_render_failure_is_fatal(self):
        shot = {"speech": "The fox rabbit and owl ran.",
                "story_cast": ("fox", "rabbit", "owl")}
        with patch("astra_v2.unified_story_engine.ensemble_frame", return_value=False) as render:
            with self.assertRaises(CreativeReject):
                draw_story_frame(object(), shot, .2)
            self.assertTrue(render.call_args.args[1]["experimental_ensemble"])

    def test_optimized_pillow_motion_is_now_shared(self):
        from astra_v2 import story_motion
        from experimental import motion_profiles
        self.assertIs(story_motion.evaluate, motion_profiles.evaluate)
        self.assertEqual(story_motion.evaluate(1.25),
                         story_motion.evaluate(1.25))
        self.assertGreater(story_motion.evaluate(2.3).walk, .95)

    def test_true_pillow_frames_are_rendered(self):
        for names in (("owl",), ("fox", "rabbit"),
                      ("fox", "rabbit", "owl")):
            with self.subTest(cast=names):
                shot = {"story_cast": names,
                        "speech": "The friends looked for the lantern.",
                        "story_visual_seed": "qa-unified",
                        "story_beat": "reveal", "story_action": "look"}
                canvas = Image.new("RGB", (1080, 1920))
                before = canvas.copy()
                self.assertIn(draw_story_frame(canvas, shot, .4),
                              ("solo", "duo", "ensemble"))
                self.assertIsNotNone(ImageChops.difference(canvas, before).getbbox())

    def test_newly_introduced_characters_persist_without_cast_reset(self):
        from astra_v2.story_forge import catalog
        from studio_renderer import make_plan
        # This authored plot has an owl from its opening beat, then introduces
        # a mouse and rabbit together in beat three. Keep the fixture exact so
        # catalog ordering or unrelated solo stories cannot change the contract.
        story = next(s for s in catalog(limit=256)
                     if s.get("title") == "The Owl and the Last Library Light")
        with patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
            plan = make_plan(dict(story))
        casts = [tuple(shot.get("story_cast") or ()) for shot in plan]
        self.assertTrue(all("owl" in cast for cast in casts))
        self.assertIn("mouse", casts[2])
        self.assertIn("rabbit", casts[2])
        self.assertTrue(all(set(a).issubset(b)
                            for a, b in zip(casts, casts[1:])))

    def test_real_studio_plan_keeps_duo_cast(self):
        from astra_v2.story_forge import catalog
        from studio_renderer import make_plan
        source = next(s for s in catalog(limit=256)
                      if s["title"] == "The Fox and Rabbit's Last Lantern")
        with patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
            plan = make_plan(source)
        self.assertEqual(len(plan), 4)
        self.assertTrue(all(shot.get("story_cast") == ("fox", "rabbit")
                            for shot in plan))


if __name__ == "__main__":
    unittest.main()
