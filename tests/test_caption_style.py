"""Caption background must be 70% transparent (30% opacity, alpha 77)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image

from astra_v2.caption_style import (
    CAPTION_BG_ALPHA, CAPTION_BG_HEX8, CAPTION_BG_RGBA,
    caption_contrast_report, composite_caption_background, composite_over,
)


class CaptionStyleTests(unittest.TestCase):
    def test_alpha_is_30_percent_opacity(self):
        self.assertEqual(CAPTION_BG_ALPHA, 77)
        self.assertAlmostEqual(CAPTION_BG_ALPHA / 255, 0.30, delta=0.005)
        self.assertAlmostEqual(1 - CAPTION_BG_ALPHA / 255, 0.70, delta=0.005)
        self.assertEqual(CAPTION_BG_RGBA[3], 77)
        self.assertTrue(CAPTION_BG_HEX8.endswith("4d"))  # 0x4d = 77

    def test_composite_math(self):
        # 30% of (18,16,28) over white -> light grey, scene mostly visible
        self.assertEqual(composite_over(CAPTION_BG_RGBA, (255, 255, 255)),
                         (183, 183, 186))
        self.assertEqual(composite_over(CAPTION_BG_RGBA, (0, 0, 0)), (5, 5, 8))

    def test_readability_carried_by_text_or_stroke(self):
        # On bright scenes the dark stroke contrasts; on dark scenes the
        # cream text contrasts. At least one must clear WCAG AA large (3:1)
        # and the pair must clear 4.5:1 somewhere in the glyph edge.
        for scene in [(255, 255, 255), (135, 206, 235), (250, 196, 52),
                      (46, 110, 52), (20, 20, 40), (0, 0, 0)]:
            r = caption_contrast_report(scene)
            self.assertGreaterEqual(
                max(r["text_contrast"], r["stroke_contrast"]), 4.5, r)

    def test_band_composites_at_30_percent_over_scene(self):
        # Pillow Draw replaces alpha; helper must truly blend.
        img = Image.new("RGBA", (200, 200), (60, 120, 50, 255))
        composite_caption_background(img, (20, 20, 180, 180), 20)
        self.assertEqual(img.getpixel((100, 100)), (47, 89, 43, 255))
        self.assertEqual(img.getpixel((5, 5)), (60, 120, 50, 255))

    def test_floating_caption_plate_pixels_alpha_77(self):
        from astra_v2.cinematic_caption_visuals import create_floating_caption
        with tempfile.TemporaryDirectory() as temp:
            path = create_floating_caption("Gold turned to leaves.",
                                           Path(temp) / "c.png", 0)
            with Image.open(path) as image:
                alpha = image.getchannel("A")
                self.assertEqual(alpha.getpixel((0, 0)), 0)  # outside plate
                histogram = alpha.histogram()
                self.assertGreater(histogram[77], 1000)  # plate pixels
                # no near-opaque background band pixels beyond text/stroke:
                # plate colour pixels carry exactly alpha 77
                px = [p for p in image.getdata() if p[:3] == (18, 16, 28)]
                self.assertTrue(px)
                # plate pixels are alpha 77; a few may be overdrawn by
                # text shadow/stroke of similar RGB at higher alpha
                self.assertGreater(
                    sum(1 for p in px if p[3] == 77) / len(px), 0.95)


if __name__ == "__main__":
    unittest.main()
