import unittest

from astra_v2.caption_scene_coverage import scene_caption_mapping_complete


class CaptionSceneCoverageTests(unittest.TestCase):
    def setUp(self):
        self.candidate = {
            "performance_scenes": [
                {"scene_id": "first", "speech": "First scene"},
                {"scene_id": "second", "speech": "Second scene"},
            ]
        }
        self.sidecar = {
            "scene_caption_coverage_complete": True,
            "scene_caption_coverage": [
                {"scene_index": 1, "scene_id": "first", "expected_words": 2,
                 "captioned_words": 2, "coverage_complete": True},
                {"scene_index": 2, "scene_id": "second", "expected_words": 2,
                 "captioned_words": 2, "coverage_complete": True},
            ],
            "captions": [
                {"scene_index": 1, "scene_id": "first", "caption": "First scene"},
                {"scene_index": 2, "scene_id": "second", "caption": "Second scene"},
            ],
        }

    def test_accepts_exact_ordered_scene_coverage(self):
        self.assertTrue(scene_caption_mapping_complete(self.candidate, self.sidecar))

    def test_rejects_boolean_scene_index(self):
        sidecar = {**self.sidecar, "captions": [dict(x) for x in self.sidecar["captions"]]}
        sidecar["captions"][0]["scene_index"] = True
        self.assertFalse(scene_caption_mapping_complete(self.candidate, sidecar))

    def test_rejects_unhashable_scene_identity(self):
        sidecar = {**self.sidecar, "captions": [dict(x) for x in self.sidecar["captions"]]}
        sidecar["captions"][0]["scene_id"] = ["first"]
        self.assertFalse(scene_caption_mapping_complete(self.candidate, sidecar))

    def test_rejects_boolean_word_counts_in_coverage_summary(self):
        sidecar = {**self.sidecar, "scene_caption_coverage": [dict(x) for x in self.sidecar["scene_caption_coverage"]]}
        sidecar["scene_caption_coverage"][0]["expected_words"] = True
        self.assertFalse(scene_caption_mapping_complete(self.candidate, sidecar))


if __name__ == "__main__":
    unittest.main()
