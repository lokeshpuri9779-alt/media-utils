import unittest

from astra_v2.artwork_remediation_queue import (
    build_artwork_remediation_queue,
    classify_artwork_review_task,
)


def task(issue=None, shot=1):
    result = {
        "content_id": "story-a",
        "scene_id": f"story-a:shot:{shot}",
        "shot": shot,
        "scene_identity_status": "bound",
        "archive_eligible": False,
        "publication_approval": False,
        "independent_review": {"approved": False},
        "source_lanes": [0],
        "authored_fields": {"speech": "The door opened.", "visual": "door"},
        "renderer_issue": issue,
    }
    return result


def packet(tasks):
    return {
        "schema_version": 1,
        "kind": "astra_consolidated_independent_scene_artwork_review_packet",
        "source_lanes": list(range(9)),
        "task_count": len(tasks),
        "tasks": tasks,
        "review_status": "pending_human_artwork_and_provenance_review",
        "semantic_quality": "not_verified",
        "automatic_approval": False,
        "automatic_image_generation": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


class ArtworkRemediationQueueTests(unittest.TestCase):
    def test_classifies_signal_graphic_issue(self):
        result = classify_artwork_review_task(task(
            "signal_graphic_does_not_depict_narrated_event"
        ))
        self.assertEqual(result["remediation_category"],
                         "scene_specific_signal_artwork")
        self.assertEqual(result["priority"], 1)

    def test_classifies_human_actor_issue(self):
        result = classify_artwork_review_task(task(
            "human_actor_not_supported_by_directed_icons"
        ))
        self.assertEqual(result["remediation_category"],
                         "character_led_artwork")

    def test_classifies_interaction_issue(self):
        result = classify_artwork_review_task(task(
            "subject_icon_cannot_depict_narrated_interaction"
        ))
        self.assertEqual(result["remediation_category"],
                         "multi_subject_interaction_artwork")

    def test_unknown_issue_stays_in_standard_human_review(self):
        result = classify_artwork_review_task(task("future_renderer_issue"))
        self.assertEqual(result["remediation_category"],
                         "standard_scene_artwork_review")
        self.assertEqual(result["priority"], 2)

    def test_preserves_source_task_without_mutation(self):
        source = task("human_actor_not_supported_by_directed_icons")
        original = dict(source)
        result = classify_artwork_review_task(source)
        self.assertEqual(source, original)
        self.assertEqual(result["source_task"], original)

    def test_builds_deterministic_queue_and_keeps_all_gates_closed(self):
        result = build_artwork_remediation_queue(packet([
            task("future_renderer_issue", 3),
            task("signal_graphic_does_not_depict_narrated_event", 1),
        ]))
        self.assertEqual(result["task_count"], 2)
        self.assertEqual(result["category_counts"], {
            "scene_specific_signal_artwork": 1,
            "standard_scene_artwork_review": 1,
        })
        self.assertEqual(result["tasks"][0]["priority"], 1)
        self.assertFalse(result["automatic_generation"])
        self.assertFalse(result["automatic_approval"])
        self.assertFalse(result["publication_approval"])
        self.assertFalse(result["publication_triggered"])

    def test_rejects_packet_with_open_publication_gate(self):
        source = packet([task()])
        source["publication_approval"] = True
        with self.assertRaisesRegex(ValueError, "untrusted_consolidated_review_packet"):
            build_artwork_remediation_queue(source)

    def test_rejects_unbound_or_mismatched_scene(self):
        source_task = task()
        source_task["scene_id"] = "different:shot:1"
        with self.assertRaisesRegex(ValueError, "unsafe_or_unbound_artwork_task"):
            build_artwork_remediation_queue(packet([source_task]))

    def test_rejects_duplicate_scene_identity(self):
        with self.assertRaisesRegex(ValueError, "duplicate_artwork_task_identity"):
            build_artwork_remediation_queue(packet([task(), task()]))


if __name__ == "__main__":
    unittest.main()
