import unittest

from astra_v2.caption_scene_mapping import scene_caption_mapping_report


class CaptionSceneMappingTests(unittest.TestCase):
    def setUp(self):
        self.candidate = {"performance_scenes": [
            {"scene_id": "hook", "speech": "A clear opening."},
            {"role": "visual_only"},
            {"scene_id": "payoff", "speech": "The answer is revealed."},
        ]}
        self.sidecar = {
            "scene_caption_coverage_complete": True,
            "scene_caption_coverage": [
                {"scene_index": 1, "scene_id": "hook", "expected_words": 3,
                 "captioned_words": 3, "coverage_complete": True},
                {"scene_index": 3, "scene_id": "payoff", "expected_words": 4,
                 "captioned_words": 4, "coverage_complete": True},
            ],
            "captions": [
                {"scene_index": 1, "scene_id": "hook", "caption": "A clear opening."},
                {"scene_index": 3, "scene_id": "payoff", "caption": "The answer is revealed."},
            ],
        }

    def test_accepts_exact_mapping_with_nonspoken_source_scene_gap(self):
        report = scene_caption_mapping_report(self.candidate, self.sidecar)
        self.assertTrue(report["complete"])
        self.assertEqual(report["scene_count"], 2)

    def test_rejects_caption_text_moved_to_another_scene(self):
        self.sidecar["captions"][0]["scene_id"] = "payoff"
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])

    def test_rejects_source_scene_order_reversal(self):
        self.sidecar["captions"].reverse()
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])

    def test_rejects_duplicate_or_unexpected_coverage_summary_rows(self):
        self.sidecar["scene_caption_coverage"].append(
            dict(self.sidecar["scene_caption_coverage"][0])
        )
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])

    def test_rejects_missing_scene_caption(self):
        self.sidecar["captions"].pop()
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])

    def test_rejects_sidecar_without_scene_mapping(self):
        self.sidecar = {"captions": [{"caption": "A clear opening."}]}
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])

    def test_rejects_duplicate_source_scene_identity(self):
        self.candidate["performance_scenes"][2]["scene_id"] = "hook"
        self.assertFalse(scene_caption_mapping_report(self.candidate, self.sidecar)["complete"])


if __name__ == "__main__":
    unittest.main()
