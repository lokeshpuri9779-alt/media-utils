import unittest

from astra_v2.artwork_gap_image_queue import build_image_queue


def report():
    return {
        "schema_version": 2,
        "report_type": "fiction_scene_artwork_repair_queue",
        "publication_approval": False,
        "automatic_image_generation": False,
        "semantic_quality": "not_verified",
        "lane": 4,
        "items": [{
            "content_id": "story-1",
            "missing_shots": [{"shot": 2, "scene_id": "story-1:shot:2"}],
            "story_context": {
                "content_id": "story-1",
                "title": "A small story",
                "story_beats": [
                    {"speech": "The first event happens.", "visual_prompt": "First event"},
                    {"speech": "The second event happens.", "visual_prompt": "Second event"},
                ],
            },
        }],
    }


class ArtworkGapImageQueueTests(unittest.TestCase):
    def test_converts_report_without_changing_story_scene_order(self):
        queue = build_image_queue(report())
        self.assertEqual(queue["queued_stories"], 1)
        story = queue["rewrites"][0]["story"]
        self.assertEqual([beat["speech"] for beat in story["story_beats"]],
                         ["The first event happens.", "The second event happens."])
        self.assertEqual(queue["rewrites"][0]["gap_scene_ids"], ["002"])
        self.assertFalse(queue["automatic_approval"])
        self.assertFalse(queue["publication_approval"])
        self.assertFalse(queue["publication_triggered"])

    def test_merges_duplicate_rows_for_same_story_and_deduplicates_scenes(self):
        source = report()
        duplicate = {
            "content_id": "story-1",
            "missing_shots": [
                {"shot": 1, "scene_id": "story-1:shot:1"},
                {"shot": 2, "scene_id": "story-1:shot:2"},
            ],
            "story_context": source["items"][0]["story_context"],
        }
        source["items"].append(duplicate)
        queue = build_image_queue(source)
        self.assertEqual(queue["queued_stories"], 1)
        self.assertEqual(queue["rewrites"][0]["gap_scene_ids"], ["002", "001"])

    def test_rejects_duplicate_content_id_with_different_story_context(self):
        source = report()
        duplicate = {
            "content_id": "story-1",
            "missing_shots": [{"shot": 1, "scene_id": "story-1:shot:1"}],
            "story_context": {
                "content_id": "story-1",
                "title": "A different story version",
                "story_beats": [{"speech": "A different event."}],
            },
        }
        source["items"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicate_story_context_mismatch"):
            build_image_queue(source)

    def test_rejects_report_that_claims_approval(self):
        source = report()
        source["publication_approval"] = True
        with self.assertRaisesRegex(ValueError, "untrusted_artwork_gap_report"):
            build_image_queue(source)

    def test_rejects_story_identity_mismatch(self):
        source = report()
        source["items"][0]["story_context"]["content_id"] = "other-story"
        with self.assertRaisesRegex(ValueError, "story_identity_mismatch"):
            build_image_queue(source)

    def test_skips_incomplete_story_context(self):
        source = report()
        source["items"][0]["story_context"]["story_beats"][1]["speech"] = ""
        queue = build_image_queue(source)
        self.assertEqual(queue["queued_stories"], 0)

    def test_does_not_queue_gap_without_proven_scene_identity(self):
        source = report()
        source["items"][0]["missing_shots"] = [{"shot": 2}]
        queue = build_image_queue(source)
        self.assertEqual(queue["queued_stories"], 0)

    def test_rejects_composite_scene_id_with_wrong_story_identity(self):
        source = report()
        source["items"][0]["missing_shots"] = [
            {"shot": 2, "scene_id": "other-story:shot:2"}
        ]
        queue = build_image_queue(source)
        self.assertEqual(queue["queued_stories"], 0)

    def test_rejects_numeric_scene_id_that_conflicts_with_shot(self):
        source = report()
        source["items"][0]["missing_shots"] = [
            {"shot": 2, "scene_id": "001"}
        ]
        queue = build_image_queue(source)
        self.assertEqual(queue["queued_stories"], 0)


if __name__ == "__main__":
    unittest.main()
