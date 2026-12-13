import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from astra_v2.cinematic_scene_art import SCENES, generate, render


class CinematicSceneArtTests(unittest.TestCase):
    def test_scenes_have_distinct_compositions(self):
        images = [render(scene, (360, 640)) for scene in SCENES]
        hashes = {hashlib.sha256(image.tobytes()).hexdigest() for image in images}
        self.assertEqual(len(hashes), len(SCENES))

    def test_each_scene_is_deterministic(self):
        for scene in SCENES:
            with self.subTest(scene=scene):
                self.assertEqual(render(scene, (360, 640)).tobytes(),
                                 render(scene, (360, 640)).tobytes())

    def test_manifest_is_review_only_and_hashes_match(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = generate(Path(folder), (360, 640))
            self.assertFalse(manifest["approved_for_publication"])
            self.assertEqual(len(manifest["assets"]), len(SCENES))
            for asset in manifest["assets"]:
                self.assertEqual(asset["status"], "pending_review")
                self.assertFalse(asset["approved_for_publication"])
                raw = (Path(folder) / asset["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), asset["sha256"])
                with Image.open(Path(folder) / asset["path"]) as image:
                    self.assertEqual(image.size, (360, 640))


if __name__ == "__main__":
    unittest.main()
