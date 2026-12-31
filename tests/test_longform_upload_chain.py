"""Long-form upload chain must not depend on the disabled preload workflow.

Regression: astra-v2-longform triggered only on workflow_run of
"ASTRA V2 - Preload Approved Videos", whose jobs are if: false and
manual-only, so it never ran; and the publisher excluded long media
(allow_long=False) with ASTRA_PRELOAD_ENABLED=0, so no long artifact
could ever be consumed. Long videos therefore never uploaded.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LongformUploadChainTests(unittest.TestCase):
    def test_longform_workflow_has_own_schedule_and_dispatch(self):
        wf = (ROOT / ".github/workflows/astra-v2-longform.yml").read_text()
        self.assertIn("schedule:", wf)
        self.assertIn("workflow_dispatch:", wf)
        # Slots match choose_episode (07:05 / 19:05 IST).
        self.assertIn("35 1 * * *", wf)
        self.assertIn("35 13 * * *", wf)
        self.assertIn("ASTRA_LONG_ONLY: '1'", wf)

    def test_publisher_consumes_long_artifact_only_when_due(self):
        src = (ROOT / "astra_v2/run.py").read_text()
        self.assertIn("allow_long=bool(long_due)", src)
        self.assertIn("only_long=bool(long_due and not preload_enabled)", src)
        self.assertNotIn("dedicated_longform_lane_only", src)
        # Cooldown recheck before upload remains.
        self.assertIn("longform_12h_cooldown", src)

    def test_preload_queue_only_long_filter(self):
        src = (ROOT / "astra_v2/preload_queue.py").read_text()
        self.assertIn("only_long=False", src)
        self.assertIn('if only_long and candidate["format"] != "long":', src)
        # Trusted-run gate unchanged: only the two preload workflows.
        self.assertIn('"ASTRA V2 - Long-form Preload"', src)


if __name__ == "__main__":
    unittest.main()
