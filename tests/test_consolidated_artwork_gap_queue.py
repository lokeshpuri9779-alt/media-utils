import unittest

from astra_v2.consolidated_artwork_gap_queue import build_consolidated_image_queue


def lane_report(lane, content_id="story-1", shots=(1,)):
    beats = [
        {"speech": "The first event happens.", "visual_prompt": "First event"},
        {"speech": "The second event happens.", "visual_prompt": "Second event"},
        {"speech": "The third event happens.", "visual_prompt": "Third event"},
    ]
    return {
        "schema_version": 2,
        "report_type": "fiction_scene_artwork_repair_queue",
        "publication_approval": False,
        "automatic_image_generation": False,
        "semantic_quality": "not_verified",
        "lane": lane,
        "items": [{
            "content_id": content_id,
            "missing_shots": [
                {"shot": shot, "scene_id": f"{content_id}:shot:{shot}"}
                for shot in shots
            ],
            "story_context": {
                "content_id": content_id,
                "title": "A small story",
                "story_beats": beats,
            },
        }],
    }


class ConsolidatedArtworkGapQueueTests(unittest.TestCase):
    def test_merges_same_story_across_lanes_and_deduplicates_scenes(self):
        queue = build_consolidated_image_queue([
            lane_report(0, shots=(2, 1)),
            lane_report(1, shots=(1, 3)),
        ])
        self.assertEqual(queue["queued_stories"], 1)
        self.assertEqual(queue["rewrites"][0]["gap_scene_ids"],
                         ["001", "002", "003"])
        self.assertEqual(queue["rewrites"][0]["source_lanes"], [0, 1])

    def test_keeps_distinct_stories_separate(self):
        queue = build_consolidated_image_queue([
            lane_report(0, content_id="story-a"),
            lane_report(1, content_id="story-b"),
        ])
        self.assertEqual(queue["queued_stories"], 2)

    def test_rejects_conflicting_story_context_across_lanes(self):
        first = lane_report(0)
        second = lane_report(1)
        second["items"][0]["story_context"]["title"] = "Changed version"
        with self.assertRaisesRegex(ValueError, "cross_lane_story_context_mismatch"):
            build_consolidated_image_queue([first, second])

    def test_rejects_duplicate_lane_reports(self):
        with self.assertRaisesRegex(ValueError, "duplicate_source_lane"):
            build_consolidated_image_queue([
                lane_report(2), lane_report(2, content_id="story-2")
            ])

    def test_rejects_invalid_lane(self):
        with self.assertRaisesRegex(ValueError, "invalid_source_lane"):
            build_consolidated_image_queue([lane_report(9)])

    def test_require_all_lanes_rejects_incomplete_set(self):
        with self.assertRaisesRegex(ValueError, "incomplete_lane_set"):
            build_consolidated_image_queue(
                [lane_report(0)], require_all_lanes=True)

    def test_require_all_lanes_accepts_complete_set(self):
        queue = build_consolidated_image_queue(
            [lane_report(lane, content_id=f"story-{lane}")
             for lane in range(9)],
            require_all_lanes=True)
        self.assertEqual(queue["source_lanes"], list(range(9)))
        self.assertEqual(queue["source_report_count"], 9)

    def test_keeps_all_automation_and_publication_gates_closed(self):
        queue = build_consolidated_image_queue([lane_report(0)])
        self.assertFalse(queue["automatic_generation"])
        self.assertFalse(queue["automatic_approval"])
        self.assertFalse(queue["publication_approval"])
        self.assertFalse(queue["publication_triggered"])


if __name__ == "__main__":
    unittest.main()
