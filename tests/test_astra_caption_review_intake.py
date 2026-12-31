import json
from pathlib import Path
import tempfile
import unittest

from tools.astra_caption_review_intake import build_intake, inspect_bundle


def make_bundle(root, lane="psychology", claim_sensitive=False):
    bundle = root / f"astra-short-{lane}-123"
    bundle.mkdir()
    candidate = {
        "kind": "github_local_caption_content", "content_type": lane,
        "content_id": "review-candidate-1", "title": "Review candidate",
        "research_sources": [{"url": "https://example.com"}],
        "editorial_evidence": {
            "classification": "claim_sensitive_lane" if claim_sensitive else "creative",
            "source_context_status": "provided_unverified",
            "human_fact_check_required": claim_sensitive,
        },
        "approved": False, "production_ready": False, "published": False,
    }
    review = {
        "candidate_id": "review-candidate-1",
        "approved": False, "production_ready": False, "published": False,
        "render": {"quality_check": "passed", "published": False,
                   "resolution": "1080x1920", "burned_in_captions": True,
                   "caption_coverage_complete": True},
    }
    captions = {"fps": 30, "burned_in": True, "caption_coverage_complete": True,
                "captions": [{"caption": "A caption", "start": 0, "end": 2}]}
    for name, value in (("candidate.json", candidate),
                        ("rayvan-short.review.json", review),
                        ("rayvan-short.captions.json", captions)):
        (bundle / name).write_text(json.dumps(value), encoding="utf-8")
    (bundle / "rayvan-short.mp4").write_bytes(b"x" * 2048)
    return bundle


class CaptionReviewIntakeTests(unittest.TestCase):
    def test_valid_review_only_candidate_enters_editorial_intake_not_publisher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_bundle(root)
            result = build_intake(root, "123")
            self.assertEqual(result["candidate_count"], 1)
            self.assertEqual(result["candidates"][0]["intake_status"], "awaiting_editorial_review")
            for key in ("production_approval", "production_ready", "publisher_eligible",
                        "queue_written", "published", "publication_authority"):
                self.assertIs(result[key] if key in result else result["candidates"][0][key], False)

    def test_claim_sensitive_candidate_requires_fact_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_bundle(root, "trending_topics", True)
            item = build_intake(root, "123")["candidates"][0]
            self.assertEqual(item["intake_status"], "awaiting_human_fact_check")
            self.assertFalse(item["publisher_eligible"])

    def test_approval_flag_flip_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = make_bundle(root)
            candidate = json.loads((bundle / "candidate.json").read_text())
            candidate["production_ready"] = True
            (bundle / "candidate.json").write_text(json.dumps(candidate))
            with self.assertRaisesRegex(ValueError, "review_only_flags_must_remain_false"):
                inspect_bundle(bundle, "psychology")

    def test_bad_render_is_rejected_and_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = make_bundle(root)
            review = json.loads((bundle / "rayvan-short.review.json").read_text())
            review["render"]["quality_check"] = "failed"
            (bundle / "rayvan-short.review.json").write_text(json.dumps(review))
            result = build_intake(root, "123")
            self.assertEqual(result["candidate_count"], 0)
            self.assertEqual(result["rejected_count"], 1)

    def test_review_intake_accepts_partial_batch_completion_events(self):
        workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "astra-caption-review-intake.yml"
        content = workflow.read_text(encoding="utf-8")
        self.assertIn("types: [completed]", content)
        self.assertNotIn("workflow_run.conclusion == 'success'", content)
        self.assertIn("workflow_run.head_branch == 'main'", content)
        self.assertIn("workflow_run.head_repository.full_name == github.repository", content)

    def test_invalid_run_id_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "invalid_source_run_id"):
                build_intake(Path(tmp), "../123")


if __name__ == "__main__":
    unittest.main()
