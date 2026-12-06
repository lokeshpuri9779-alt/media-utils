import json
import tempfile
import unittest
from pathlib import Path

from tools.astra_scene_background_review_queue import build_queue


class SceneBackgroundReviewQueueTests(unittest.TestCase):
    def test_lists_only_exact_scene_pending_portrait_candidates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art/shorts/backgrounds").mkdir(parents=True)
            rows = []
            for scene, status in (("observatory", "pending_review"),
                                  ("city", "approved"),
                                  ("underwater", "pending_review")):
                rel = f"art/shorts/backgrounds/{scene}.png"
                (root / rel).write_bytes(b"fixture")
                rows.append({
                    "id": scene, "path": rel, "kind": "background",
                    "format": "shorts", "scene": scene, "tags": [scene],
                    "status": status, "style": "stylized-illustration",
                    "sha256": "a" * 64,
                })
            manifest = root / "art/manifest.json"
            manifest.parent.mkdir(exist_ok=True)
            manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
            result = build_queue(manifest, scenes=("observatory", "city", "underwater"))
            by_scene = {item["scene"]: item for item in result["scenes"]}
            self.assertEqual(by_scene["observatory"]["candidate_count"], 1)
            self.assertEqual(by_scene["city"]["candidate_count"], 0)
            self.assertEqual(by_scene["underwater"]["candidate_count"], 1)
            self.assertTrue(result["scenes"][0]["human_review_required"])
            self.assertFalse(result["approval_changed"])
            self.assertFalse(result["publication_authorized"])

    def test_supports_legacy_pack_manifest_without_status_or_scene_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art/shorts/backgrounds").mkdir(parents=True)
            rows = []
            for scene in ("observatory", "city", "underwater", "desert"):
                rel = f"art/shorts/backgrounds/{scene}-0001.png"
                (root / rel).write_bytes(b"fixture")
                rows.append({
                    "id": f"shorts-{scene}-0001",
                    "path": rel,
                    "kind": "background",
                    "tags": [scene, "background", "shorts", "environment"],
                })
            manifest = root / "art/manifest.json"
            manifest.parent.mkdir(exist_ok=True)
            manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
            result = build_queue(manifest)
            self.assertEqual(result["total_candidates"], 4)
            self.assertEqual([x["candidate_count"] for x in result["scenes"]], [1, 1, 1, 1])
            self.assertTrue(all(x["candidates"][0]["status"] == "pending_review"
                                for x in result["scenes"]))
            self.assertFalse(result["approval_changed"])
            self.assertFalse(result["publication_authorized"])

    def test_rejects_invalid_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art").mkdir()
            manifest = root / "art/manifest.json"
            manifest.write_text('{"assets": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                build_queue(manifest, limit=0)


if __name__ == "__main__":
    unittest.main()
