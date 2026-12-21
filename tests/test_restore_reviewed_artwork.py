import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from astra_v2.restore_reviewed_artwork import restore_reviewed_artwork
from astra.asset_library import load_assets
from unittest.mock import patch
from artwork_review_test_utils import reviewer_keypair, signed_archive_review


class Store:
    def __init__(self, path):
        self.path = path
    def verify(self, record, *, refresh=False):
        return self.path


class RestoreArtworkTests(unittest.TestCase):
    def setUp(self):
        self.private_key, public_key = reviewer_keypair()
        self.key_patch = patch.dict("os.environ", {"ASTRA_ART_REVIEW_PUBLIC_KEY": public_key})
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
    def test_requires_independent_review_and_restores_exact_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new("RGB", (540, 960))
            draw = ImageDraw.Draw(image)
            for y in range(960):
                draw.line((0, y, 539, y), fill=(y % 220 + 15, (y * 3) % 220 + 15, (y * 5) % 220 + 15))
            source = root / "source.png"
            image.save(source)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1", "approved": 0, "assets": [
                {"id": "scene-001", "status": "pending_review", "source_status": "review_only", "category": "background", "story_content_id": "story-a",
                 "scene_id": "001", "artifact": {"sha256": digest, "uri": "test://art"}}]}))
            decisions = root / "decisions.json"
            decisions.write_text("{}")
            with self.assertRaisesRegex(ValueError, "no_independently_reviewed_artwork"):
                restore_reviewed_artwork(receipt, decisions, root / "render", Store(source))
            legacy = {"approved": True, "sha256": digest,
                      "semantic_match": True, "character_continuity": True}
            decisions.write_text(json.dumps({"scene-001": legacy}))
            with self.assertRaisesRegex(ValueError, "artwork review document schema is invalid"):
                restore_reviewed_artwork(receipt, decisions, root / "render", Store(source))
            archive_row = json.loads(receipt.read_text())["assets"][0]
            signed = signed_archive_review(archive_row, self.private_key)
            decisions.write_text(json.dumps({"scene-001": signed}))
            result = restore_reviewed_artwork(receipt, decisions, root / "render", Store(source))
            self.assertEqual(result["restored"], 1)
            assets = load_assets(result["manifest"])
            self.assertEqual(assets[0]["story_content_id"], "story-a")
            self.assertEqual(assets[0]["scene_id"], "001")
            self.assertEqual(assets[0]["sha256"], digest)
            invalid = signed_archive_review(archive_row, self.private_key)
            invalid["signature_ed25519"] = "A" * 88
            decisions.write_text(json.dumps({"scene-001": invalid}))
            with self.assertRaisesRegex(ValueError, "independent artwork reviewer signature is invalid"):
                restore_reviewed_artwork(receipt, decisions, root / "render", Store(source))


if __name__ == "__main__":
    unittest.main()
