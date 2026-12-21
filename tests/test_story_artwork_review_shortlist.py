import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from astra_v2.story_asset_preflight import inspect_story_assets


class StoryArtworkReviewShortlistTests(unittest.TestCase):
    def _pack(self, root, entries):
        art = root / "art"
        art.mkdir(parents=True)
        for entry in entries:
            Image.new("RGB", (720, 1280), "navy").save(root / entry["path"])
        (art / "manifest.json").write_text(
            json.dumps({"assets": entries}), encoding="utf-8"
        )

    def test_pending_review_background_is_surfaced_but_never_approved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._pack(root, [{
                "id": "observatory-review-01",
                "path": "art/observatory-review-01.png",
                "kind": "background",
                "license": "original",
                "source": "ASTRA original procedural illustration",
                "artist": "ASTRA original procedural generator",
                "status": "pending_review",
                "tags": ["observatory"],
            }])
            story = {
                "content_id": "review-only-test",
                "story_beats": [{"speech": "At night she entered the observatory."}],
            }
            result = inspect_story_assets(story, root)
            shot = result["shots"][0]
            self.assertEqual(shot["review_candidate_asset_ids"], ["observatory-review-01"])
            self.assertRegex(shot["review_candidate_hashes"]["observatory-review-01"], r"^[0-9a-f]{64}$")
            self.assertTrue(shot["review_candidates_pending_human_approval"])
            self.assertFalse(shot["has_verified_match"])
            self.assertEqual(shot["candidate_asset_ids"], [])
            self.assertFalse(result["all_shots_matched"])
            self.assertFalse(result["approved_for_publication"])
            self.assertEqual(result["semantic_quality"], "not_verified")


    def test_legacy_pack_without_status_is_review_pending_not_approved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            art = root / "art"
            art.mkdir()
            Image.new("RGB", (720, 1280), "navy").save(art / "observatory-legacy.png")
            (art / "manifest.json").write_text(json.dumps({"assets": [{
                "id": "observatory-legacy",
                "path": "art/observatory-legacy.png",
                "kind": "background",
                "license": "original",
                "source": "ASTRA original illustration",
                "artist": "ASTRA",
                "tags": ["observatory"],
            }]}), encoding="utf-8")
            result = inspect_story_assets(
                {"story_beats": [{"speech": "She entered the observatory."}]}, root
            )
            shot = result["shots"][0]
            self.assertEqual(shot["review_candidate_asset_ids"], ["observatory-legacy"])
            self.assertTrue(shot["review_candidates_pending_human_approval"])
            self.assertEqual(shot["candidate_asset_ids"], [])
            self.assertFalse(result["approved_for_publication"])

    def test_unapproved_wide_background_is_not_shortlistable_for_shorts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            art = root / "art"
            art.mkdir()
            Image.new("RGB", (1280, 720), "navy").save(art / "city-wide.png")
            (art / "manifest.json").write_text(json.dumps({"assets": [{
                "id": "city-wide",
                "path": "art/city-wide.png",
                "kind": "background",
                "license": "original",
                "source": "ASTRA original illustration",
                "artist": "ASTRA",
                "status": "pending_review",
                "tags": ["city"],
            }]}), encoding="utf-8")
            result = inspect_story_assets(
                {"story_beats": [{"speech": "They crossed the city."}]}, root
            )
            self.assertEqual(result["shots"][0]["review_candidate_asset_ids"], [])
            self.assertFalse(result["approved_for_publication"])


if __name__ == "__main__":
    unittest.main()
