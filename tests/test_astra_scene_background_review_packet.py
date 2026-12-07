import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_scene_background_review_packet import render_packet


class SceneBackgroundReviewPacketTests(unittest.TestCase):
    def test_renders_pending_candidates_without_approving_them(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            art = root / "art"
            assets = art / "shorts" / "backgrounds"
            assets.mkdir(parents=True)
            rows = []
            for scene in ("observatory", "city", "underwater", "desert"):
                rel = f"art/shorts/backgrounds/{scene}.png"
                Image.new("RGB", (540, 960), (20, 40, 60)).save(root / rel)
                rows.append({
                    "id": f"shorts-{scene}-0001", "path": rel,
                    "kind": "background", "format": "shorts", "scene": scene,
                    "tags": [scene, "background", "shorts", "environment"],
                    "status": "pending_review", "style": "stylized-illustration",
                    "sha256": "a" * 64, "license": "original",
                    "source": "ASTRA", "artist": "ASTRA",
                })
            manifest = art / "manifest.json"
            manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
            out = root / "review"
            result = render_packet(manifest, out)
            self.assertEqual(result["candidate_count_rendered"], 4)
            self.assertFalse(result["approval_changed"])
            self.assertFalse(result["publication_authorized"])
            self.assertTrue(result["human_review_required"])
            self.assertTrue((out / "scene-background-review-contact-sheet.jpg").is_file())
            queue = json.loads((out / "scene-background-review-queue.json").read_text())
            self.assertTrue(all(c["status"] == "pending_review"
                                for s in queue["scenes"] for c in s["candidates"]))


if __name__ == "__main__":
    unittest.main()
