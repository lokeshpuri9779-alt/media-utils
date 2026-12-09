import os
import unittest
from unittest.mock import patch

import astra_v2.preflight as preflight


class ReconcileOnlyTests(unittest.TestCase):
    def test_processing_video_is_retained_without_render_or_state_churn(self):
        state = {
            "version": 2,
            "day": "2026-12-05",
            "attempts": 1,
            "confirmed_today": 0,
            "last_outcome": "quality_skip",
            "pending": {
                "video-processing-1": {
                    "content_id": "story-1",
                    "title": "A pending story",
                    "uploaded_at": "2026-12-05T10:00:00+00:00",
                }
            },
            "published": {},
        }

        class FakeYoutube:
            def __init__(self, expected_id):
                if expected_id != "UC1234567890123456789012":
                    raise AssertionError("channel lock was not preserved")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def authorize(self):
                return {"id": "UC1234567890123456789012"}

            def status(self, video_id):
                if video_id != "video-processing-1":
                    raise AssertionError("unexpected video ID")
                return {"privacyStatus": "public", "uploadStatus": "uploaded"}

        writes = []
        env = {
            "ASTRA_RECONCILE_ONLY": "1",
            "ASTRA_CHANNEL": "rayvan",
            "GITHUB_OUTPUT": "",
        }
        with patch.dict(os.environ, env), \
             patch.object(preflight, "read_json", return_value=state), \
             patch.object(preflight, "state_for_day", side_effect=lambda value: value), \
             patch.object(preflight, "write_json", side_effect=lambda path, value: writes.append((path, value))), \
             patch.object(preflight, "Youtube", FakeYoutube), \
             patch.object(preflight, "channel_config", return_value=("rayvan", "UC1234567890123456789012")), \
             patch.object(preflight, "due", side_effect=AssertionError("render due must not run")):
            report = preflight.main()

        self.assertEqual(report["outcome"], "processing")
        self.assertFalse(report["render_due"])
        self.assertEqual(report["reason"], "status_reconciliation_only")
        self.assertEqual(report["pending_video_ids"], ["video-processing-1"])
        self.assertEqual(state["last_outcome"], "quality_skip")
        self.assertTrue(state["pending"]["video-processing-1"])
        self.assertFalse(any(path == preflight.STATE_FILE for path, _ in writes))


if __name__ == "__main__":
    unittest.main()
