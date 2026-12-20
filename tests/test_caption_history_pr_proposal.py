import json
import unittest
from pathlib import Path

from astra_v2.caption_history_pr_proposal import _parse_history, build_history_pr_proposal
from astra_v2.github_local_story_generator import _fingerprint


def row(title, premise):
    return {"title": title, "premise": premise, "fingerprint": _fingerprint(premise)}


def jsonl(rows):
    return "".join(json.dumps(item, ensure_ascii=False) + "\n"
                   for item in rows)


def report(run_id="789"):
    lanes = [
        "brain_puzzle", "science_explained", "india_gk", "money_business",
        "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
    ]
    return {
        "run_id": run_id,
        "batch_result": "success",
        "batch_complete": True,
        "history_merge_blocked": False,
        "review_only": True,
        "published": False,
        "candidate_files_found": 9,
        "rendered_packages_verified": 9,
        "required_lanes": lanes,
        "verified_lanes": lanes,
        "missing_lanes": [],
        "unexpected_lanes": [],
        "duplicate_lanes": [],
        "rejected_packages": [],
        "new_history_records": 1,
    }


class CaptionHistoryPRProposalTests(unittest.TestCase):
    def test_existing_repository_history_is_accepted_without_rewriting(self):
        history = Path("data/story_history.jsonl").read_text(encoding="utf-8")
        rows = _parse_history(history, "repository history")
        self.assertGreater(len(rows), 0)

    def test_builds_deterministic_append_only_proposal_without_side_effect_claims(self):
        base = [row("Existing", "A telescope observes a distant comet crossing the night sky.")]
        added = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        proposal = build_history_pr_proposal(jsonl(base), jsonl(base + added), report(), "789")
        self.assertEqual(proposal["added_records"], 1)
        self.assertEqual(proposal["run_id"], "789")
        self.assertIsNone(proposal["base_commit_sha"])
        self.assertTrue(proposal["append_only"])
        self.assertFalse(proposal["branch_created"])
        self.assertFalse(proposal["commit_created"])
        self.assertFalse(proposal["pull_request_created"])
        self.assertFalse(proposal["publication_authorized"])
        self.assertEqual(proposal["history_jsonl"], jsonl(base + added))

    def test_pr_workflow_is_manual_stale_checked_and_never_auto_merges(self):
        workflow = Path(".github/workflows/astra-caption-history-pr.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertEqual(workflow.count('[[ "$GITHUB_REF" == "refs/heads/main" ]]'), 2)
        self.assertIn("This privileged workflow must be dispatched from main.", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn('if: ${{ inputs.create_pr == true }}', workflow)
        self.assertGreaterEqual(workflow.count("git ls-remote origin refs/heads/main"), 2)
        self.assertNotIn('git checkout --detach "$base_sha"', workflow)
        self.assertIn("cp /tmp/base-story-history.jsonl data/story_history.jsonl", workflow)
        self.assertIn("Proposal base-history digest mismatch", workflow)
        self.assertIn('p.get("schema") != "astra.caption.history_pr_proposal.v1"', workflow)
        self.assertIn('p.get("review_only") is not True', workflow)
        self.assertIn('("branch_created", "commit_created", "pull_request_created", "publication_authorized")', workflow)
        self.assertIn("Proposal branch is not derived from the proposal digest", workflow)
        self.assertIn("from astra_v2.caption_history_pr_proposal import _parse_history", workflow)
        self.assertIn('proposed_rows = _parse_history(history, "proposal history")', workflow)
        self.assertIn("Proposal added-record count does not match validated JSONL", workflow)
        self.assertIn("Proposal base/total record counts do not match validated JSONL", workflow)
        self.assertIn('history.encode("utf-8").startswith(base_history)', workflow)
        self.assertIn("gh pr create", workflow)
        self.assertNotIn("gh pr merge", workflow)
        self.assertNotIn("--auto", workflow)
        self.assertIn('git push origin "HEAD:refs/heads/$PROPOSAL_BRANCH"', workflow)
        self.assertNotIn("git push origin HEAD:main", workflow)
        self.assertNotIn("youtube.upload", workflow)
        self.assertNotIn("upload_video", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("pull-requests: write", workflow)
        prepare_job, create_job = workflow.split("  create-review-pr:", 1)
        self.assertNotIn("contents: write", prepare_job)
        self.assertNotIn("pull-requests: write", prepare_job)
        self.assertIn("contents: write", create_job)
        self.assertIn("pull-requests: write", create_job)
        self.assertTrue(create_job.lstrip().startswith("name: Create review-only pull request\n    needs: prepare-proposal\n    if: ${{ inputs.create_pr == true }}"))

    def test_daily_writer_is_not_silently_cut_over_or_mixed_with_pr_builder(self):
        batch = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text()
        proposal = Path(".github/workflows/astra-caption-history-pr.yml").read_text()
        self.assertIn("git push origin HEAD:main", batch)
        self.assertIn("contents: write", batch)
        self.assertIn("workflow_dispatch:", proposal)
        self.assertNotIn("schedule:", proposal)
        self.assertNotIn("\n  push:", proposal)
        self.assertNotIn("\n  pull_request:", proposal)
        self.assertIn("default: false", proposal)
        self.assertIn("inputs.create_pr == true", proposal)
    def test_binds_proposal_to_exact_source_commit(self):
        item = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        sha = "a" * 40
        proposal = build_history_pr_proposal("", jsonl([item]), report(), "789", sha)
        self.assertEqual(proposal["base_commit_sha"], sha)
        with self.assertRaisesRegex(ValueError, "lowercase 40-character"):
            build_history_pr_proposal("", jsonl([item]), report(), "789", "A" * 40)
        with self.assertRaisesRegex(ValueError, "digits"):
            build_history_pr_proposal("", jsonl([item]), report(), "run-789")

    def test_rejects_incomplete_or_unsuccessful_batch(self):
        added = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        for field, value in (("batch_result", "failure"), ("batch_complete", False),
                             ("history_merge_blocked", True)):
            bad = report()
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_history_pr_proposal("", jsonl(added), bad, "789")

    def test_rejects_duplicate_lane_entries_and_boolean_counts(self):
        item = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        bad = report()
        bad["verified_lanes"] = bad["verified_lanes"] + [bad["verified_lanes"][0]]
        with self.assertRaisesRegex(ValueError, "exact nine-lane"):
            build_history_pr_proposal("", jsonl([item]), bad, "789")
        bad = report()
        bad["candidate_files_found"] = True
        with self.assertRaisesRegex(ValueError, "exactly nine"):
            build_history_pr_proposal("", jsonl([item]), bad, "789")
        bad = report()
        bad["new_history_records"] = True
        with self.assertRaisesRegex(ValueError, "count does not match"):
            build_history_pr_proposal("", jsonl([item]), bad, "789")

    def test_rejects_incomplete_lane_evidence_and_wrong_addition_count(self):
        item = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        bad = report()
        bad["verified_lanes"] = bad["verified_lanes"][:-1]
        with self.assertRaisesRegex(ValueError, "exact nine-lane"):
            build_history_pr_proposal("", jsonl([item]), bad, "789")
        bad = report()
        bad["new_history_records"] = 2
        with self.assertRaisesRegex(ValueError, "count does not match"):
            build_history_pr_proposal("", jsonl([item]), bad, "789")

    def test_rejects_wrong_run_id_and_published_report(self):
        added = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        with self.assertRaisesRegex(ValueError, "run ID"):
            build_history_pr_proposal("", jsonl(added), report("999"), "789")
        bad = report()
        bad["published"] = True
        with self.assertRaisesRegex(ValueError, "unpublished"):
            build_history_pr_proposal("", jsonl(added), bad, "789")

    def test_rejects_rewrite_or_reordering_of_existing_history(self):
        first = row("First", "A telescope observes a distant comet crossing the night sky.")
        second = row("Second", "A hidden archive reveals an unusual map beneath an old city library.")
        third = row("Third", "An old bridge hides a forgotten mechanism beneath its stone foundation.")
        with self.assertRaisesRegex(ValueError, "unchanged prefix"):
            build_history_pr_proposal(jsonl([first, second]), jsonl([second, first, third]), report(), "789")

    def test_rejects_duplicate_fingerprints_and_invalid_fingerprint(self):
        item = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_history_pr_proposal("", jsonl([item, item]), report(), "789")
        invalid = dict(item, fingerprint="0" * 64)
        with self.assertRaisesRegex(ValueError, "invalid premise fingerprint"):
            build_history_pr_proposal("", jsonl([invalid]), report(), "789")

    def test_preserves_exact_base_history_bytes(self):
        item = row("Existing", "A telescope observes a distant comet crossing the night sky.")
        base = json.dumps(item, ensure_ascii=False, separators=(",", ": ")) + "\n"
        added = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        proposed = base + json.dumps(added, ensure_ascii=False) + "\n"
        result = build_history_pr_proposal(base, proposed, report(), "789")
        self.assertTrue(result["history_jsonl"].startswith(base))
        with self.assertRaisesRegex(ValueError, "complete JSONL record"):
            build_history_pr_proposal(base.rstrip("\n"), proposed, report(), "789")

    def test_rejects_noncanonical_jsonl_and_empty_proposal(self):
        item = row("New", "A hidden archive reveals an unusual map beneath an old city library.")
        with self.assertRaisesRegex(ValueError, "canonical"):
            build_history_pr_proposal("", json.dumps(item, separators=(",", ":")) + "\n", report(), "789")
        with self.assertRaisesRegex(ValueError, "no new"):
            build_history_pr_proposal(jsonl([item]), jsonl([item]), report(), "789")


if __name__ == "__main__":
    unittest.main()
