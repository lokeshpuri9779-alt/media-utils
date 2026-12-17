"""Regression: pending YouTube uploads survive publisher process restarts."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from astra_v2.control import read_json, state_for_day, write_json
from astra_v2.run import reconcile


class PendingRestartTests(unittest.TestCase):
    def test_pending_to_published_across_two_state_restores(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "publisher-state.json"
            state = state_for_day()
            day = state["day"]
            state["pending"]["video-restart-1"] = {
                "content_id": "story-restart-1",
                "day": day,
                "title": "A New Story",
                "format": "short",
                "uploaded_at": state["created_at"],
                "story_beats": [
                    {"story_prop_id": "parcel-1", "story_prop_state": "damaged",
                     "story_prop_owner": None},
                    {"story_prop_id": "parcel-1", "story_prop_state": "repaired",
                     "story_prop_repair_transition": True, "story_prop_owner": "mara"},
                ],
            }
            write_json(path, state)

            # A new scheduled run restores the state but YouTube is still processing.
            first = state_for_day(read_json(path))
            youtube = Mock()
            youtube.status.return_value = {
                "privacyStatus": "public", "uploadStatus": "uploaded"
            }
            self.assertEqual(reconcile(youtube, first), [])
            self.assertIn("video-restart-1", first["pending"])
            self.assertEqual(first["confirmed_today"], 0)
            write_json(path, first)

            # Another scheduled run sees YouTube's final processing result.
            second = state_for_day(read_json(path))
            youtube.status.return_value = {
                "privacyStatus": "public", "uploadStatus": "processed"
            }
            legacy = SimpleNamespace(CONTENT_META={}, record_video=Mock())
            history_path = Path(directory) / "verified-story-history.json"
            with patch.dict("sys.modules", {"cloud_once": legacy}), patch.dict(
                "os.environ", {"ASTRA_STORY_HISTORY_PATH": str(history_path)}
            ):
                self.assertEqual(reconcile(youtube, second), ["video-restart-1"])
            history = read_json(history_path)
            saved_story = history["stories"][0]
            self.assertEqual(saved_story["story_beats"][0]["story_prop_state"], "damaged")
            self.assertEqual(saved_story["story_beats"][1]["story_prop_state"], "repaired")
            self.assertTrue(saved_story["story_beats"][1]["story_prop_repair_transition"])
            self.assertEqual(saved_story["story_beats"][1]["story_prop_owner"], "mara")
            self.assertNotIn("video-restart-1", second["pending"])
            self.assertEqual(second["published"]["story-restart-1"]["video_id"],
                             "video-restart-1")
            self.assertEqual(second["confirmed_today"], 1)
            write_json(path, second)

            # A further restart must not count or upload the same video again.
            third = state_for_day(read_json(path))
            self.assertEqual(reconcile(youtube, third), [])
            self.assertEqual(third["confirmed_today"], 1)
            self.assertEqual(len(third["published"]), 1)
            self.assertEqual(third["pending"], {})
            legacy.record_video.assert_called_once()


if __name__ == "__main__":
    unittest.main()
