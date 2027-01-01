import json
import unittest
from pathlib import Path

from astra_v2.caption_history_pr_proposal import _parse_history, build_history_pr_proposal
from astra_v2.caption_history_pr_artifact import validate_proposal_artifact
from astra_v2.branch_protection_policy import validate_branch_protection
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


class BranchProtectionPolicyTests(unittest.TestCase):
    def valid_policy(self):
        return {
            "required_pull_request_reviews": {
                "required_approving_review_count": 1,
                "dismiss_stale_reviews": True,
            },
            "required_status_checks": {
                "strict": True,
                "contexts": [],
                "checks": [{"context": "caption-contracts"}],
            },
            "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
        }

    def test_accepts_complete_policy_with_modern_check_context(self):
        validate_branch_protection(self.valid_policy())

    def test_rejects_missing_or_weak_protections(self):
        cases = [
            ("reviews", lambda p: p.update(required_pull_request_reviews=None)),
            ("approval_count", lambda p: p["required_pull_request_reviews"].update(required_approving_review_count=0)),
            ("stale_reviews", lambda p: p["required_pull_request_reviews"].update(dismiss_stale_reviews=False)),
            ("strict", lambda p: p["required_status_checks"].update(strict=False)),
            ("required_check", lambda p: p["required_status_checks"].update(checks=[])),
            ("force_push", lambda p: p.update(allow_force_pushes={"enabled": True})),
            ("deletion", lambda p: p.update(allow_deletions={"enabled": True})),
        ]
        for name, mutate in cases:
            policy = self.valid_policy()
            mutate(policy)
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_branch_protection(policy)

    def test_rejects_boolean_approval_count_and_empty_policy(self):
        policy = self.valid_policy()
        policy["required_pull_request_reviews"]["required_approving_review_count"] = True
        with self.assertRaisesRegex(ValueError, "approving review"):
            validate_branch_protection(policy)
        with self.assertRaises(ValueError):
            validate_branch_protection({})


class CaptionHistoryPRProposalTests(unittest.TestCase):
    def test_existing_repository_history_is_accepted_without_rewriting(self):
        history = Path("data/story_history.jsonl").read_text(encoding="utf-8")
        rows = _parse_history(history, "repository history")
        self.assertGreater(len(rows), 0)

    def test_lane_history_schema_is_read_only_prefix(self):
        lane_row = row("Lane", "A lighthouse keeper counts ships that never arrive.")
        lane_row.update({
            "content_id": "rayvan-lane",
            "hook_pattern": "curiosity_gap",
            "lane": "mystery",
            "status": "render_verified",
            "story_text": "A lighthouse keeper counts ships.",
            "visual_asset_fingerprints": ["asset-1"],
        })
        rows = _parse_history(jsonl([lane_row]), "repository history")
        self.assertEqual(rows, [lane_row])
        # The lane schema may never be used for new additions.
        with self.assertRaisesRegex(ValueError, "caption record schema"):
            build_history_pr_proposal("", jsonl([lane_row]), report(), "789")
        # Blank lane metadata still fails closed.
        lane_row["lane"] = "  "
        with self.assertRaisesRegex(ValueError, "missing fields"):
            _parse_history(jsonl([lane_row]), "repository history")

    def test_legacy_repository_schemas_are_read_only_prefix(self):
        legacy = row("Legacy", "A telescope observes a distant comet crossing the night sky.")
        legacy.update({
            "content_id": "rayvan-legacy",
            "status": "render_verified",
            "story_text": "A telescope observes a comet.",
            "visual_asset_fingerprints": ["asset-1"],
        })
        added = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        proposal = build_history_pr_proposal(
            jsonl([legacy]), jsonl([legacy] + added), report(), "789")
        self.assertTrue(proposal["history_jsonl"].startswith(jsonl([legacy])))
        self.assertEqual(proposal["base_records"], 1)
        # Legacy schema may never be used for new additions.
        with self.assertRaisesRegex(ValueError, "caption record schema"):
            build_history_pr_proposal("", jsonl([legacy]), report(), "789")
        # Unknown schemas still fail closed.
        unknown = dict(added[0], extra="nope")
        with self.assertRaisesRegex(ValueError, "unexpected schema"):
            _parse_history(jsonl([unknown]), "repository history")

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

    def test_proposal_artifact_validator_accepts_exact_proposal(self):
        base = [row("Existing", "A telescope observes a distant comet crossing the night sky.")]
        additions = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        base_bytes = jsonl(base).encode("utf-8")
        sha = "a" * 40
        proposal = build_history_pr_proposal(jsonl(base), jsonl(base + additions), report(), "789", sha)
        validated = validate_proposal_artifact(
            proposal, base_bytes, sha, "789", proposal["branch"]
        )
        self.assertEqual(validated, proposal["history_jsonl"].encode("utf-8"))

    def test_proposal_artifact_validator_rejects_identity_and_side_effect_changes(self):
        additions = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        sha = "b" * 40
        base_bytes = b""
        proposal = build_history_pr_proposal("", jsonl(additions), report(), "789", sha)
        mutations = (
            ("schema", "wrong"),
            ("review_only", False),
            ("published", True),
            ("branch_created", True),
            ("commit_created", True),
            ("pull_request_created", True),
            ("publication_authorized", True),
            ("changed_path", "other.json"),
            ("append_only", False),
            ("run_id", "999"),
            ("base_commit_sha", "c" * 40),
            ("branch", "untrusted-branch"),
        )
        for field, value in mutations:
            bad = dict(proposal)
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_proposal_artifact(bad, base_bytes, sha, "789", proposal["branch"])

    def test_proposal_artifact_validator_rejects_digest_and_count_tampering(self):
        additions = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        sha = "d" * 40
        proposal = build_history_pr_proposal("", jsonl(additions), report(), "789", sha)
        for field, value in (
            ("proposed_sha256", "0" * 64),
            ("base_sha256", "0" * 64),
            ("added_records", True),
            ("base_records", False),
            ("total_records", 2),
        ):
            bad = dict(proposal)
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_proposal_artifact(bad, b"", sha, "789", proposal["branch"])

    def test_proposal_artifact_validator_reparses_fingerprints_and_duplicate_records(self):
        additions = [row("New", "A hidden archive reveals an unusual map beneath an old city library.")]
        sha = "e" * 40
        proposal = build_history_pr_proposal("", jsonl(additions), report(), "789", sha)
        bad = dict(proposal)
        bad["history_jsonl"] = json.dumps(dict(additions[0], fingerprint="0" * 64)) + "\n"
        import hashlib
        bad["proposed_sha256"] = hashlib.sha256(bad["history_jsonl"].encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, "invalid premise fingerprint"):
            validate_proposal_artifact(bad, b"", sha, "789", bad["branch"])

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
        self.assertIn("from astra_v2.caption_history_pr_artifact import validate_proposal_artifact", workflow)
        self.assertIn("validate_proposal_artifact(", workflow)
        self.assertIn("Require verified main branch protection", workflow)
        self.assertIn('gh api "repos/$GITHUB_REPOSITORY/branches/main/protection"', workflow)
        self.assertIn("python -m astra_v2.branch_protection_policy main-protection.json", workflow)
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

    def test_artifact_validator_is_in_both_proposal_ci_path_filters(self):
        workflow = Path(".github/workflows/astra-caption-history-proposal-tests.yml").read_text()
        push_paths, pull_paths = workflow.split("  pull_request:", 1)
        self.assertIn('"astra_v2/caption_history_pr_artifact.py"', push_paths)
        self.assertIn('"astra_v2/caption_history_pr_artifact.py"', pull_paths)
        self.assertIn("astra_v2/caption_history_pr_artifact.py", workflow)

    def test_daily_writer_is_not_silently_cut_over_or_mixed_with_pr_builder(self):
        batch = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text()
        proposal = Path(".github/workflows/astra-caption-history-pr.yml").read_text()
        self.assertIn("git push origin HEAD:main", batch)
        self.assertIn("contents: write", batch)
        self.assertIn("workflow_dispatch:", proposal)
        self.assertNotIn("schedule:", proposal)
        self.assertNotIn("\\n  push:", proposal)
        self.assertNotIn("\\n  pull_request:", proposal)
        self.assertIn("default: false", proposal)
        self.assertIn("inputs.create_pr == true", proposal)

        # Planned rotation (owner decision 2027-01-01): the batch no longer
        # fans out all nine lanes equally. Lane selection comes from the
        # nine-lane planner matrix, money/trending are retired, and the
        # manifest lane vocabulary stays aligned with the planner.
        self.assertIn("python3 -m astra_v2.nine_lane_planner matrix", batch)
        self.assertIn(
            "matrix: ${{ fromJSON(needs.select-planned-lanes.outputs.matrix) }}",
            batch)
        from astra_v2.caption_lane_batch_manifest import LANES as manifest_lanes
        from astra_v2.nine_lane_planner import (
            ACTIVE_LANES, NINE_LANES, RETIRED_LANES, plan_rotation,
        )
        self.assertEqual(tuple(manifest_lanes), tuple(NINE_LANES))
        self.assertEqual(set(RETIRED_LANES), {"money_business", "trending_topics"})
        planned = [entry["lane"] for entry in
                   plan_rotation(9, seed="2027-01-01") if entry["lane"]]
        self.assertTrue(planned)
        self.assertTrue(all(lane in ACTIVE_LANES for lane in planned))
        self.assertFalse(set(planned) & set(RETIRED_LANES))
        for cron in ('cron: "30 1 * * *"', 'cron: "30 7 * * *"',
                     'cron: "30 10 * * *"'):
            self.assertIn(cron, batch)
        self.assertEqual(batch.count("- cron:"), 3)
        self.assertIn("max-parallel: 3", batch)
        self.assertIn("cancel-in-progress: false", batch)
        self.assertIn("No YouTube upload.", batch)

    def test_cutover_plan_preserves_security_and_migration_blockers(self):
        plan = Path("docs/ASTRA_CAPTION_HISTORY_PR_CUTOVER.md").read_text()
        self.assertIn("still writes originality history directly to `main`", plan)
        self.assertIn("not a trusted-workflow boundary", plan)
        self.assertIn("branches were last observed unprotected", plan)
        self.assertIn("has not been dispatched with `create_pr=true`", plan)
        self.assertIn("Gate 1 — establish repository governance", plan)
        self.assertIn("Gate 2 — establish a trusted privileged workflow", plan)
        self.assertIn("Gate 3 — prove the proposal path without creating a PR", plan)
        self.assertIn("Gate 4 — explicit review-only PR trial", plan)
        self.assertIn("Gate 5 — controlled daily-writer cutover", plan)
        self.assertIn("leave the daily writer and proposal workflow architecture unchanged", plan)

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
