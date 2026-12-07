import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_episode_cinematic_review_packet import build_episode_packet


class EpisodeCinematicReviewPacketTests(unittest.TestCase):
    def _fixture(self, root):
        art = root / "wikimedia-intake/art/shorts/backgrounds"
        art.mkdir(parents=True)
        entries = []
        for index, scene in enumerate(("observatory", "city", "underwater", "desert")):
            path = art / f"{scene}.png"
            Image.new("RGB", (900, 1600), (40 + index, 60, 80)).save(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            entries.append({
                "id": f"{scene}-candidate", "kind": "background",
                "format": "shorts", "scene": scene, "tags": [scene],
                "style": "cinematic-photoreal", "status": "pending_review",
                "license": "CC-BY-4.0",
                "source": f"https://upload.wikimedia.org/{scene}.png",
                "source_page": f"https://commons.wikimedia.org/wiki/File:{scene}.png",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "artist": f"Artist {scene}", "attribution": f"Artist {scene}, CC BY 4.0",
                "path": f"art/shorts/backgrounds/{scene}.png", "sha256": digest,
            })
        manifest = root / "wikimedia-intake/art/cinematic-background-intake.json"
        manifest.write_text(json.dumps({"assets": entries}), encoding="utf-8")
        return manifest

    def test_packet_is_episode_scoped_and_never_approves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._fixture(root)
            out = root / "review"
            result = build_episode_packet(
                root / "wikimedia-intake", manifest, out,
                episode_id="rayvan-season-01-episode-02",
                required_scenes=["observatory", "city", "observatory"],
            )
            self.assertEqual(result["candidate_count"], 2)
            self.assertEqual(result["required_scenes"], ["observatory", "city"])
            template = json.loads((out / result["decision_template"]).read_text())
            self.assertEqual(template["episode_id"], "rayvan-season-01-episode-02")
            self.assertTrue(all(row["decision"] == "" for row in template["decisions"]))
            self.assertFalse(template["production_manifest_modified"])
            self.assertFalse(template["render_authorized"])
            self.assertFalse(template["publication_authorized"])
            decision = template["decisions"][0]
            self.assertEqual(decision["source_page"], "https://commons.wikimedia.org/wiki/File:observatory.png")
            self.assertEqual(decision["license_url"], "https://creativecommons.org/licenses/by/4.0/")
            self.assertEqual(decision["attribution"], "Artist observatory, CC BY 4.0")
            self.assertTrue((out / result["contact_sheet"]).is_file())

    def test_hash_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._fixture(root)
            data = json.loads(manifest.read_text())
            data["assets"][0]["sha256"] = "0" * 64
            manifest.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "sha256_mismatch"):
                build_episode_packet(
                    root / "wikimedia-intake", manifest, root / "review",
                    episode_id="rayvan-season-01-episode-01",
                    required_scenes=["observatory"],
                )


if __name__ == "__main__":
    unittest.main()
