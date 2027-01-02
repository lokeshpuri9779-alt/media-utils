"""Live Studio caption bands must be 70% transparent, not opaque.

Lokesh's spec (2027-01-01) lives in astra_v2.caption_style (alpha
77/255), but the live render_frame formats drew opaque RGB bands, so
published Shorts never showed it. These tests pin the wiring: the
band helper truly blends at 30% opacity, preserves the RGB frame the
encoder expects, and every band format in render_frame uses it.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw

import studio_renderer as studio
from astra_v2.caption_style import CAPTION_BG_RGBA, composite_over


class CaptionBandTests(unittest.TestCase):
    def test_band_blends_at_30_percent_over_scene(self):
        im = Image.new("RGB", (400, 300), (60, 120, 50))
        studio._draw_caption_band(im, (50, 100, 350, 200), radius=20)
        self.assertEqual(im.mode, "RGB")
        self.assertEqual(im.getpixel((200, 150)),
                         composite_over(CAPTION_BG_RGBA, (60, 120, 50)))
        # Scene stays mostly visible: not the old opaque (8, 12, 23).
        self.assertNotEqual(im.getpixel((200, 150)), (8, 12, 23))
        self.assertEqual(im.getpixel((5, 5)), (60, 120, 50))

    def test_band_over_bright_scene_stays_transparent(self):
        im = Image.new("RGB", (400, 300), (255, 255, 255))
        studio._draw_caption_band(im, (50, 100, 350, 200), radius=20)
        self.assertEqual(im.getpixel((200, 150)), (183, 183, 186))

    def test_all_band_formats_use_helper(self):
        source = (Path(__file__).resolve().parents[1]
                  / "studio_renderer.py").read_text(encoding="utf-8")
        # Definition plus cinematic, animated_infographic, default.
        self.assertGreaterEqual(source.count("_draw_caption_band(im,"), 3)
        for opaque in ("rounded_rectangle((118,1530,900,1636),radius=18,fill=(5,8,14))",
                       "rounded_rectangle((170,1450,910,1560),radius=28,fill=(8,12,23))",
                       "rounded_rectangle((126,1470,880,1578),radius=20,fill=(8,12,23))"):
            self.assertNotIn(opaque, source)

    def test_caption_text_stroke_renders(self):
        im = Image.new("RGB", (800, 200), (200, 200, 200))
        d = ImageDraw.Draw(im)
        studio.fit_text(d, "The bell falls silent", (50, 50, 750, 150),
                        size=42, fill=(242, 245, 250), max_lines=2,
                        stroke_width=3, stroke_fill=(0, 0, 0))
        colours = {pixel for pixel in im.getdata()}
        self.assertIn((0, 0, 0), colours)  # dark stroke present

    def test_caption_qa_reports_transparency(self):
        report = studio.caption_qa_report(
            [{"speech": "The bell falls silent tonight"}])
        self.assertEqual(report["caption_band_bg_transparency"], 0.70)
        self.assertEqual(report["caption_band_bg_alpha"], 77)


if __name__ == "__main__":
    unittest.main()
