import unittest

from astra_v2.story_visual_review_packet import snapshot, build_packet


def story_fixture():
    return {
        "content_id": "scene-packet-1",
        "genre": "fiction",
        "title": "The Missing Key",
        "story_beats": [
            {"speech": f"Scene {i} reveals the next clue.",
             "visual_prompt": f"A fox discovers clue number {i}."}
            for i in range(1, 5)
        ],
    }


def plan_fixture():
    return [
        {"start": 0.0, "duration": 2.0},
        {"start": 2.0, "duration": 2.0},
        {"start": 4.0, "duration": 2.0},
        {"start": 6.0, "duration": 2.0},
    ]


def evidence_fixture(source):
    digest = "a" * 64
    receipt = {
        "content_id": source["content_id"],
        "video_sha256": digest,
        "shot_count": 4,
        "shots": [{"status": "composited", "shot": i} for i in range(1, 5)],
    }
    manifest = {
        "source_mp4_sha256": digest,
        "contact_sheet_sha256": "b" * 64,
        "scene_count": 4,
        "coverage": "one decoded frame at each supplied scene midpoint",
        "scenes": [
            {"scene_id": f"{i:03d}", "sample_time_seconds": t,
             "frame_decoded": True}
            for i, t in enumerate([1.0, 3.0, 5.0, 7.0], 1)
        ],
        "pixel_semantics": "not_verified",
        "approved_for_publication": False,
    }
    return receipt, manifest


class FullSceneReviewPacketIntegrationTests(unittest.TestCase):
    def test_every_scene_links_to_its_actual_narration_midpoint(self):
        source = snapshot(story_fixture(), plan_fixture())
        self.assertEqual(source["beat_midpoint_times_seconds"], [1.0, 3.0, 5.0, 7.0])
        receipt, manifest = evidence_fixture(source)
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["sample_alignment"], "planned_storybeat_midpoints")
        self.assertEqual(packet["frame_sample_count"], 4)
        self.assertEqual([row["contact_sheet_frame_index"] for row in packet["beats"]],
                         [1, 2, 3, 4])
        self.assertEqual([row["decoded_frame_time_seconds"] for row in packet["beats"]],
                         [1.0, 3.0, 5.0, 7.0])
        self.assertTrue(all(row["narrated_action_visible"] == "not_verified"
                            for row in packet["beats"]))
        self.assertFalse(packet["publication_approval"])

    def test_rejects_scene_midpoint_mismatch(self):
        source = snapshot(story_fixture(), plan_fixture())
        receipt, manifest = evidence_fixture(source)
        manifest["scenes"][2]["sample_time_seconds"] = 5.25
        with self.assertRaisesRegex(ValueError, "storybeat_frame_timestamps_mismatch"):
            build_packet(source, receipt, manifest)

    def test_rejects_missing_or_reordered_scene_frame(self):
        source = snapshot(story_fixture(), plan_fixture())
        receipt, manifest = evidence_fixture(source)
        manifest["scenes"][1]["scene_id"] = "004"
        with self.assertRaisesRegex(ValueError, "invalid_scene_frame_evidence"):
            build_packet(source, receipt, manifest)

    def test_never_aligns_if_storyboard_timing_is_missing(self):
        source = snapshot(story_fixture(), [])
        receipt, manifest = evidence_fixture(source)
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["sample_alignment"], "not_established")
        self.assertTrue(all(row["contact_sheet_frame_index"] is None
                            for row in packet["beats"]))
        self.assertFalse(packet["publication_approval"])


if __name__ == "__main__":
    unittest.main()
