import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.visual_review_queue import review_queue


class VisualReviewQueueTests(unittest.TestCase):
    def _history_files(self, folder):
        state = Path(folder) / "state.json"
        stories = Path(folder) / "stories.json"
        state.write_text(json.dumps({}), encoding="utf-8")
        stories.write_text(json.dumps({"stories": []}), encoding="utf-8")
        return str(state), str(stories)

    def test_renderer_blocker_becomes_exact_scene_art_request(self):
        story = {
            "content_id": "fox-bridge-01",
            "title": "The Fox and the Bridge",
            "story_beats": [
                {"speech": "The fox finds a broken bridge.", "visual": "forest"},
                {"speech": "Mara fastens the cable.", "visual": "bridge",
                 "story_subject": "mara", "action": "fasten_cable",
                 "visual_prompt": "Mara in a blue coat secures the bridge cable.",
                 "story_environment": "mountain"},
            ],
        }
        issue = ("publication_renderer_incompatible: shot 2: Directed scene "
                 "requires verified scene artwork: human_actor_not_supported_by_directed_icons")
        with tempfile.TemporaryDirectory() as folder:
            state, history = self._history_files(folder)
            with patch("astra_v2.visual_review_queue.load_history", return_value=[]), \
                 patch("astra_v2.visual_review_queue.catalog", return_value=[story]), \
                 patch("astra_v2.visual_review_queue.candidate_issues", return_value=[issue]):
                result = review_queue(state, history)
        self.assertEqual(result["renderer_art_request_count"], 1)
        self.assertEqual(result["visual_review_count"], 1)
        row = result["stories"][0]
        self.assertEqual(row["review_type"], "scene_art_required")
        request = row["scene_art_request"]
        self.assertEqual(request["shot"], 2)
        self.assertEqual(request["subject"], "mara")
        self.assertEqual(request["action"], "fasten_cable")
        self.assertEqual(request["environment"], "mountain")
        self.assertEqual(request["asset_scope"], "exact_story_and_scene_required")
        self.assertFalse(request["publication_approval"])
        self.assertFalse(result["publication_approval"])
        self.assertTrue(result["read_only"])

    def test_complete_repair_packet_is_attached_without_approval(self):
        story = {
            "content_id": "fox-bridge-02",
            "title": "The Fox and the Bridge",
            "story_beats": [{"speech": "Mara secures the bridge cable."}],
        }
        issue = ("publication_renderer_incompatible: shot 1: Directed scene "
                 "requires verified scene artwork: human_actor_not_supported_by_directed_icons")
        packet = {
            "content_id": "fox-bridge-02",
            "story_context": {"story_cast": [{"name": "Mara", "clothing": "blue coat"}]},
            "missing_shots": [{
                "shot": 1,
                "authored_context": {
                    "source": "unmodified_story_input",
                    "authored_fields": {"speech": "Mara secures the bridge cable."},
                    "review_only": True,
                },
            }],
            "publication_approval": False,
            "semantic_quality": "not_verified",
            "repair_status": "manual_scene_and_art_review_required",
        }
        with tempfile.TemporaryDirectory() as folder:
            state, history = self._history_files(folder)
            with patch("astra_v2.visual_review_queue.load_history", return_value=[]), \\
                 patch("astra_v2.visual_review_queue.catalog", return_value=[story]), \\
                 patch("astra_v2.visual_review_queue.candidate_issues", return_value=[issue]), \\
                 patch("astra_v2.renderer_repair_queue.build_renderer_repair_gap",
                       return_value=packet) as build_packet:
                result = review_queue(state, history)
        build_packet.assert_called_once_with(
            story,
            "renderer_incompatible: shot 1: Directed scene requires verified scene artwork: human_actor_not_supported_by_directed_icons",
        )
        self.assertEqual(result["repair_packet_count"], 1)
        repair = result["stories"][0]["repair_packet"]
        self.assertEqual(repair["story_context"]["story_cast"][0]["name"], "Mara")
        self.assertEqual(repair["missing_shots"][0]["authored_context"]["authored_fields"]["speech"],
                         "Mara secures the bridge cable.")
        self.assertFalse(repair["publication_approval"])
        self.assertEqual(repair["semantic_quality"], "not_verified")
        self.assertEqual(repair["repair_status"], "manual_scene_and_art_review_required")
        self.assertFalse(result["publication_approval"])
        self.assertTrue(result["read_only"])

    def test_visual_variety_review_remains_available(self):
        story = {
            "content_id": "owl-library-01", "title": "The Owl's Library",
            "story_beats": [{"visual": "book"}, {"visual": "book"}],
        }
        with tempfile.TemporaryDirectory() as folder:
            state, history = self._history_files(folder)
            with patch("astra_v2.visual_review_queue.load_history", return_value=[]), \
                 patch("astra_v2.visual_review_queue.catalog", return_value=[story]), \
                 patch("astra_v2.visual_review_queue.candidate_issues",
                       return_value=["insufficient_visual_variety"]):
                result = review_queue(state, history)
        self.assertEqual(result["visual_variety_review_count"], 1)
        self.assertEqual(result["stories"][0]["review_type"], "visual_variety")
        self.assertFalse(result["stories"][0]["publication_approved_by_report"])

    def test_non_visual_rejection_does_not_enter_art_queue(self):
        story = {"content_id": "draft-01", "title": "Unreviewed draft", "story_beats": []}
        with tempfile.TemporaryDirectory() as folder:
            state, history = self._history_files(folder)
            with patch("astra_v2.visual_review_queue.load_history", return_value=[]), \
                 patch("astra_v2.visual_review_queue.catalog", return_value=[story]), \
                 patch("astra_v2.visual_review_queue.candidate_issues",
                       return_value=["not_production_ready", "narrative_duplicate"]):
                result = review_queue(state, history)
        self.assertEqual(result["visual_review_count"], 0)
        self.assertEqual(result["status"], "clear")


if __name__ == "__main__":
    unittest.main()
