from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-caption-nine-lane-publish.yml").read_text()
SINGLE = (ROOT / ".github/workflows/astra-caption-lane-publish.yml").read_text()


class CaptionNineLaneSerialPublisherTests(unittest.TestCase):
    def test_live_batch_requires_explicit_confirmation_and_protected_main(self):
        self.assertIn("PUBLISH_ALL_NINE_PUBLIC_SHORTS", WORKFLOW)
        self.assertIn("dry_run_only", WORKFLOW)
        self.assertIn('GITHUB_REF" = "refs/heads/main"', WORKFLOW)
        self.assertIn("branches/main", WORKFLOW)
        self.assertIn("test \"true\"", WORKFLOW)

    def test_exact_nine_release_runs_and_artifacts_are_verified_first(self):
        self.assertIn("validate_manifest", WORKFLOW)
        self.assertIn("astra-caption-release-bundle.yml", WORKFLOW)
        self.assertIn('run.get("conclusion") != "success"', WORKFLOW)
        self.assertIn("expired", WORKFLOW)
        self.assertIn("All nine sealed release runs and artifacts verified.", WORKFLOW)

    def test_uploads_are_serial_and_use_existing_one_shot_publisher(self):
        self.assertIn("astra-caption-lane-publish.yml", WORKFLOW)
        self.assertIn("publish_one_public_short", WORKFLOW)
        self.assertIn('for index,lane in enumerate(lanes,1):', WORKFLOW)
        self.assertIn("time.sleep(20)", WORKFLOW)
        self.assertIn("automatic_retry", WORKFLOW)
        self.assertNotIn("--execute", WORKFLOW)

    def test_each_child_run_is_uniquely_correlated(self):
        self.assertIn("dispatch_key", WORKFLOW)
        self.assertIn("display_title", WORKFLOW)
        self.assertIn("run-name: ASTRA caption publisher /", SINGLE)
        self.assertIn("inputs.dispatch_key", SINGLE)

    def test_batch_stops_on_any_failed_or_ambiguous_upload(self):
        self.assertIn("remaining lanes halted", WORKFLOW)
        self.assertIn("do not retry", WORKFLOW)
        self.assertIn("caption-lane-upload-result.json", WORKFLOW)
        self.assertIn('"privacy_status")!="public"', WORKFLOW)
        self.assertIn('"upload_status")!="processed"', WORKFLOW)

    def test_existing_publisher_keeps_all_approval_and_attempt_gates(self):
        self.assertIn("environment: astra-caption-publication", SINGLE)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE", SINGLE)
        self.assertIn("caption_lane_attempt_ledger", SINGLE)
        self.assertIn("ASTRA_CAPTION_PUBLISH_PUBLIC_KEY", SINGLE)
        self.assertIn("caption_lane_state_reconcile", SINGLE)


if __name__ == "__main__":
    unittest.main()
