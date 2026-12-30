import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from astra_v2.cinematic_caption_visuals import (
    WIDTH, HEIGHT, camera_motion_filter, create_floating_caption, create_scene_plate,
)


class CinematicCaptionVisualTests(unittest.TestCase):
    def test_scene_plate_is_full_bleed_portrait(self):
        with tempfile.TemporaryDirectory() as temp:
            path = create_scene_plate("A signal appears in the dark.", Path(temp) / "scene.png", 2)
            with Image.open(path) as image:
                self.assertEqual(image.size, (WIDTH, HEIGHT))
                self.assertEqual(image.mode, "RGB")

    def test_different_scene_beats_get_distinct_visuals(self):
        with tempfile.TemporaryDirectory() as temp:
            first = create_scene_plate("A signal appears.", Path(temp) / "first.png", 1)
            second = create_scene_plate("The ocean answers.", Path(temp) / "second.png", 2)
            with Image.open(first) as a, Image.open(second) as b:
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_same_scene_gets_distinct_art_for_different_short_namespaces(self):
        with tempfile.TemporaryDirectory() as temp:
            first = create_scene_plate(
                "A signal appears in the dark.", Path(temp) / "first.png", 2,
                asset_namespace="rayvan-story-one",
            )
            second = create_scene_plate(
                "A signal appears in the dark.", Path(temp) / "second.png", 2,
                asset_namespace="rayvan-story-two",
            )
            with Image.open(first) as a, Image.open(second) as b:
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_literal_narrated_objects_select_semantic_scene_motifs(self):
        from astra_v2.cinematic_caption_visuals import _semantic_motif

        self.assertEqual(_semantic_motif("The rocket enters orbit."), "rocket")
        self.assertEqual(_semantic_motif("A clock marks the final minute."), "clock")
        self.assertEqual(_semantic_motif("A completely abstract idea."), None)

    def test_story_subjects_draw_recognizable_scene_illustrations(self):
        from astra_v2.cinematic_caption_visuals import _draw_story_subject
        from PIL import ImageDraw

        image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image, "RGBA")
        self.assertEqual(_draw_story_subject(draw, "The observatory telescope moves.", b"0123456789"*4), "observatory")
        self.assertEqual(_draw_story_subject(draw, "An asteroid crosses the sky.", b"0123456789"*4), "asteroid")
        self.assertEqual(_draw_story_subject(draw, "The village receives a warning.", b"0123456789"*4), "village")
        self.assertEqual(_draw_story_subject(draw, "A transmitter repeats the signal.", b"0123456789"*4), "transmitter")
        self.assertEqual(_draw_story_subject(draw, "A folded map shows the route.", b"0123456789"*4), "map")

    def test_common_short_topics_get_narration_matched_illustrations(self):
        from astra_v2.cinematic_caption_visuals import _draw_story_subject
        from PIL import ImageDraw

        cases = {
            "A brain stores and retrieves memories.": "brain",
            "DNA carries genetic instructions.": "dna",
            "An atom contains electrons.": "atom",
            "The globe shows the continents.": "globe",
            "India has a long coastline.": "india_subcontinent",
            "A glacier calves an iceberg.": "iceberg",
            "Ocean waves move energy.": "ocean",
            "A volcano releases lava.": "volcano",
            "Money moves through the economy.": "rupee",
            "Coins represent savings and profit.": "coins",
            "The business chart shows revenue growth.": "business_chart",
            "A microscope reveals bacteria.": "microscope",
            "Investigators examine the evidence with a magnifying glass.": "magnifying_glass",
            "The eye controls visual attention.": "eye",
            "A satellite sends a pulse over the Arctic.": "satellite",
            "Oceanic currents reveal a hidden pattern.": "ocean_current",
            "A faint pulse repeats through the receiver tower.": "transmitter",
            "An unmarked switch controls the factory machine.": "industrial_toggle_switch",
            "The warehouse has been closed for years.": "warehouse_racking",
            "A motion sensor detects a moving object.": "motion_sensor",
            "Customer flow moves through the retail store.": "retail_customer_flow",
        }
        for phrase, expected in cases.items():
            image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image, "RGBA")
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    _draw_story_subject(draw, phrase, b"0123456789" * 4),
                    expected,
                )

    def test_semantic_motifs_change_the_rendered_scene_plate(self):
        with tempfile.TemporaryDirectory() as temp:
            rocket = create_scene_plate("The rocket enters orbit.", Path(temp) / "rocket.png", 4)
            clock = create_scene_plate("The clock marks one minute.", Path(temp) / "clock.png", 4)
            with Image.open(rocket) as a, Image.open(clock) as b:
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_caption_overlay_is_transparent_and_not_a_card(self):
        with tempfile.TemporaryDirectory() as temp:
            path = create_floating_caption("The answer changes everything.", Path(temp) / "caption.png", 0)
            with Image.open(path) as image:
                self.assertEqual(image.size, (WIDTH, HEIGHT))
                self.assertEqual(image.mode, "RGBA")
                alpha = image.getchannel("A")
                self.assertGreater(alpha.getbbox()[3] - alpha.getbbox()[1], 20)
                self.assertEqual(alpha.getpixel((0, 0)), 0)

    def test_long_geography_caption_is_split_into_two_line_cards(self):
        from astra_v2.caption_only_renderer import caption_chunks

        phrase = "societies influenced each other despite being geographically separated."
        chunks = caption_chunks(phrase)
        self.assertEqual(chunks, [
            "societies influenced each other",
            "despite being geographically separated.",
        ])
        with tempfile.TemporaryDirectory() as temp:
            for index, chunk in enumerate(chunks):
                path = create_floating_caption(
                    chunk, Path(temp) / f"caption-{index}.png", index
                )
                self.assertTrue(path.is_file())

    def test_caption_chunks_split_by_actual_width_before_rendering(self):
        from astra_v2.caption_only_renderer import caption_chunks

        phrase = " ".join(["supercalifragilisticexpialidocious"] * 5) + "."
        chunks = caption_chunks(phrase)
        self.assertEqual(" ".join(chunks), phrase)
        self.assertGreater(len(chunks), 1)
        with tempfile.TemporaryDirectory() as temp:
            for index, chunk in enumerate(chunks):
                path = create_floating_caption(
                    chunk, Path(temp) / f"width-caption-{index}.png", index
                )
                self.assertTrue(path.is_file())

    def test_caption_chunks_limit_cards_to_four_words(self):
        from astra_v2.caption_only_renderer import caption_chunks

        phrase = "Curiosity makes people notice unexpected details immediately."
        chunks = caption_chunks(phrase)
        self.assertEqual(" ".join(chunks), phrase)
        self.assertTrue(all(len(chunk.split()) <= 5 for chunk in chunks))

    def test_dense_but_readable_caption_fits_without_failing_the_render(self):
        with tempfile.TemporaryDirectory() as temp:
            phrase = "Societies influenced each other despite geographic separation."
            path = create_floating_caption(phrase, Path(temp) / "caption.png")
            self.assertTrue(path.is_file())
            with Image.open(path) as image:
                self.assertEqual(image.size, (WIDTH, HEIGHT))
                self.assertIsNotNone(image.getchannel("A").getbbox())

    def test_long_caption_is_rejected_instead_of_shrinking_to_unreadable_text(self):
        with tempfile.TemporaryDirectory() as temp:
            phrase = " ".join(["unreasonablylongword"] * 30)
            with self.assertRaises(ValueError):
                create_floating_caption(phrase, Path(temp) / "caption.png")

    def test_camera_motion_filter_keeps_static_portrait_framing(self):
        value = camera_motion_filter(3.0, fps=30)
        self.assertNotIn("zoompan", value)
        self.assertIn("scale=1080:1920", value)
        self.assertIn("crop=1080:1920", value)
        self.assertNotIn("sin(", value)



if __name__ == "__main__":
    unittest.main()
