import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from astra.asset_library import draw_asset_for_scene, load_assets, select_asset, generate_semantic_assets


class AssetLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "art" / "assets").mkdir(parents=True)
        # Transparent foreground proves real alpha is preserved.
        # Production compositor rejects foreground images below 256x256.
        sprite = Image.new("RGBA", (300, 400), (255, 0, 0, 0))
        for x in range(50, 250):
            for y in range(50, 350):
                sprite.putpixel((x, y), (240, 100, 40, 255))
        sprite.save(self.root / "art" / "assets" / "fox.png")
        (self.root / "art" / "manifest.json").write_text(json.dumps({
            "assets": [{
                "id": "fox-main", "path": "art/assets/fox.png",
                "category": "character", "tags": ["fox", "animal"],
                "status": "approved"
            }]
        }), encoding="utf-8")
        self.manifest = self.root / "art" / "manifest.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_generates_verified_story_assets_and_manifest(self):
        result = generate_semantic_assets([
            {"visual": "flooded railway bridge", "speech": "Otter sees a bell"}
        ], output_root=self.root)
        self.assertEqual(result["generated"], 1)
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        generated = [row for row in manifest["assets"]
                     if row.get("source") == "offline-semantic-generator"]
        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0]["status"], "review_only")
        with Image.open(self.root / generated[0]["path"]) as image:
            self.assertEqual(image.size, (540, 960))
            self.assertEqual(image.mode, "RGBA")
        # The independently approved fox is still selectable, but the
        # unreviewed procedural background must not enter production.
        assets = load_assets(self.manifest)
        self.assertEqual([asset["id"] for asset in assets], ["fox-main"])

    def test_selects_matching_approved_asset(self):
        selected = select_asset({"story_subject": "fox", "visual": "forest"}, self.manifest)
        self.assertIsNotNone(selected)
        self.assertEqual(selected["id"], "fox-main")

    def test_draws_asset_into_vertical_frame(self):
        frame = Image.new("RGB", (180, 320), (12, 18, 30))
        self.assertTrue(draw_asset_for_scene(
            frame, {"story_subject": "fox", "visual": "forest"}, 1.0, self.manifest
        ))
        self.assertNotEqual(frame.getpixel((90, 160)), (12, 18, 30))

    def test_approved_character_art_honors_shot_layout_position_and_scale(self):
        asset_path = self.root / "art" / "assets" / "fox.png"
        sprite = Image.new("RGBA", (1200, 1200), (0, 0, 0, 0))
        ImageDraw.Draw(sprite).ellipse((300, 180, 900, 1080),
                                      fill=(240, 100, 40, 255))
        sprite.save(asset_path)

        def render(layout):
            frame = Image.new("RGB", (1080, 1920), (12, 18, 30))
            self.assertTrue(draw_asset_for_scene(
                frame, {"artwork_asset_id": "fox-main",
                        "story_composition": layout}, 0.0, self.manifest))
            bounds = ImageChops.difference(
                frame, Image.new("RGB", frame.size, (12, 18, 30))).getbbox()
            self.assertIsNotNone(bounds)
            return bounds

        left = render("left")
        right = render("right")
        close = render("close")
        wide = render("wide")
        self.assertLess((left[0] + left[2]) / 2, (right[0] + right[2]) / 2)
        self.assertGreater(close[2] - close[0], wide[2] - wide[0])

    def test_studio_draw_visual_uses_approved_art_layout(self):
        # Exercise the real Studio dispatch path, not only the asset helper.
        from studio_renderer import draw_visual

        def render(layout):
            frame = Image.new("RGB", (1080, 1920), (12, 18, 30))
            scene = {
                "visual": "forest",
                "artwork_manifest_path": str(self.manifest),
                "artwork_asset_id": "fox-main",
                "story_composition": layout,
            }
            draw_visual(frame, scene, 0.0, 0.5, (255, 255, 255))
            bounds = ImageChops.difference(
                frame, Image.new("RGB", frame.size, (12, 18, 30))).getbbox()
            self.assertIsNotNone(bounds)
            return bounds

        left = render("left")
        right = render("right")
        self.assertLess((left[0] + left[2]) / 2, (right[0] + right[2]) / 2)

    def test_unified_solo_renderer_applies_focal_layout(self):
        from astra_v2.unified_story_engine import _draw_solo
        from astra_v2.pillow_duo_scene import _stage

        shot = {
            "story_cast": ["fox"],
            "speech": "The fox studies a lantern.",
            "story_visual_seed": "composition-regression",
            "story_action": "look",
        }

        def subject_bounds(layout):
            configured = {**shot, "story_composition": layout}
            stage = Image.new("RGB", (1080, 1920), (12, 18, 30))
            _stage(ImageDraw.Draw(stage), configured, 0.4)
            frame = stage.copy()
            _draw_solo(frame, configured, 0.4)
            bounds = ImageChops.difference(frame, stage).getbbox()
            self.assertIsNotNone(bounds)
            return bounds

        left = subject_bounds("left")
        right = subject_bounds("right")
        left_center = (left[0] + left[2]) / 2
        right_center = (right[0] + right[2]) / 2
        self.assertLess(left_center, right_center)
        self.assertGreater(right_center - left_center, 200)

    def test_unknown_scene_keeps_existing_renderer_fallback(self):
        self.assertIsNone(select_asset({"visual": "planet", "speech": "orbit"}, self.manifest))

    def test_missing_files_are_not_selected(self):
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        data["assets"][0]["path"] = "art/assets/missing.png"
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(load_assets(self.manifest), [])


if __name__ == "__main__":
    unittest.main()
