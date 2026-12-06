import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from astra.asset_library import draw_asset_for_scene


class ApprovedCharacterCompositionTests(unittest.TestCase):
    def test_approved_character_art_honors_left_right_and_scale_layouts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            asset_path = root / "art" / "assets" / "character.png"
            asset_path.parent.mkdir(parents=True)
            asset = Image.new("RGBA", (1200, 1200), (0, 0, 0, 0))
            ImageDraw.Draw(asset).ellipse((300, 180, 900, 1080),
                                          fill=(230, 120, 50, 255))
            asset.save(asset_path)
            manifest = root / "art" / "manifest.json"
            manifest.write_text(json.dumps({"assets": [{
                "id": "reviewed-fox",
                "path": "art/assets/character.png",
                "category": "character",
                "tags": ["fox"],
                "status": "approved",
            }]}), encoding="utf-8")

            def render(layout):
                frame = Image.new("RGB", (1080, 1920), (12, 16, 28))
                self.assertTrue(draw_asset_for_scene(
                    frame, {"artwork_asset_id": "reviewed-fox",
                            "story_composition": layout},
                    manifest_path=manifest))
                pixels = frame.load()
                xs, ys = [], []
                for y in range(1920):
                    for x in range(1080):
                        if pixels[x, y] == (230, 120, 50):
                            xs.append(x)
                            ys.append(y)
                self.assertTrue(xs)
                return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)

            left = render("left")
            right = render("right")
            close = render("close")
            wide = render("wide")
            self.assertLess((left[0] + left[2]) / 2,
                            (right[0] + right[2]) / 2)
            self.assertGreater(close[2] - close[0],
                               wide[2] - wide[0])


if __name__ == "__main__":
    unittest.main()
