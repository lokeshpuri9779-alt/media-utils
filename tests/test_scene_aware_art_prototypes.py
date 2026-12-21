import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.generate_scene_aware_art_prototypes import SCENES, draw_scene, main


class SceneAwarePrototypeTests(unittest.TestCase):
    def test_every_scene_renders_a_distinct_environment_plate(self):
        hashes = set()
        for scene in SCENES:
            image = draw_scene(scene, (180, 320), 7)
            self.assertEqual(image.size, (180, 320))
            self.assertEqual(image.mode, "RGB")
            hashes.add(image.tobytes())
        self.assertEqual(len(hashes), len(SCENES))

    def test_same_scene_seed_is_deterministic(self):
        self.assertEqual(
            draw_scene("observatory", (180, 320), 3).tobytes(),
            draw_scene("observatory", (180, 320), 3).tobytes(),
        )

    def test_generator_exports_review_only_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            # Exercise CLI entrypoint without changing global process arguments.
            import sys
            old_argv = sys.argv
            try:
                sys.argv = ["generate_scene_aware_art_prototypes.py",
                            "--output", str(output), "--width", "180",
                            "--height", "320", "--variants", "1"]
                main()
            finally:
                sys.argv = old_argv
            import json
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(len(manifest["assets"]), len(SCENES))
            self.assertTrue(all(a["status"] == "pending_review" for a in manifest["assets"]))
            self.assertTrue(all(a["approved_for_publication"] is False for a in manifest["assets"]))
            self.assertTrue(all((output / a["path"]).is_file() for a in manifest["assets"]))


    def test_generated_pack_passes_integrity_validator_but_selector_keeps_it_out(self):
        import json
        import sys
        from astra_v2.illustrated_asset_validation import validate_library
        from astra_v2.quality_asset_selector import select_assets
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            old_argv = sys.argv
            try:
                sys.argv = ["generate_scene_aware_art_prototypes.py",
                            "--output", str(output), "--width", "180",
                            "--height", "320", "--variants", "1"]
                main()
            finally:
                sys.argv = old_argv
            report = validate_library(output)
            self.assertEqual(report["verified_files"], len(SCENES))
            manifest = json.loads((output / "art" / "manifest.json").read_text())
            self.assertTrue(all(a["license"] == "original" for a in manifest["assets"]))
            self.assertTrue(all(a["source"] and a["artist"] for a in manifest["assets"]))
            self.assertEqual(
                select_assets(output, kind="background", tags=("observatory",),
                              video_format="shorts", limit=5),
                [],
            )
            self.assertTrue(all(a["status"] == "pending_review" for a in manifest["assets"]))

if __name__ == "__main__":
    unittest.main()
