import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.nine_lane_planner import (
    ACTIVE_LANES, RETIRED_LANES, matrix_for_run, plan_rotation, supply_feed,
)
from astra_v2.nine_lane_supply_bridge import bridge_supply, write_queue_atomic


def cand(lane="what_if", title="Earth stops spinning at noon",
         premise="Oceans surge toward the poles as rotation halts", **kw):
    base = {"lane": lane, "title": title, "premise": premise,
            "approved": False, "production_ready": False,
            "published": False,
            "media_qa": {"passed": True, "failures": []},
            "originality": {"passed": True, "blocked": False},
            "copyright_attestation": {"original": True,
                                      "attested_by": "astra-producer"}}
    base.update(kw)
    return base


class TestRetiredLanesAndSchedule(unittest.TestCase):
    def test_rotation_excludes_money_and_trending(self):
        plan = plan_rotation(9, seed="2027-01-01")
        lanes = [p["lane"] for p in plan if p["lane"]]
        self.assertEqual(len(lanes), 9)
        self.assertTrue(set(lanes) <= set(ACTIVE_LANES))
        self.assertFalse(set(lanes) & set(RETIRED_LANES))

    def test_matrix_runs_partition_the_day(self):
        seen = []
        for run in range(3):
            matrix = matrix_for_run(run, "2027-01-01")
            self.assertEqual(len(matrix["include"]), 3)
            seen += [e["lane"] for e in matrix["include"]]
        self.assertFalse(set(seen) & set(RETIRED_LANES))
        with self.assertRaises(ValueError):
            matrix_for_run(3, "2027-01-01")

    def test_supply_feed_rejects_retired(self):
        feed = supply_feed([cand("money_business", "Rich quick",
                                 "Money secrets revealed")])
        self.assertEqual(feed["admitted"], [])
        self.assertIn("retired", feed["rejected"][0]["reason"])


class TestSupplyBridge(unittest.TestCase):
    def test_queues_gate_passing_package_for_authorisation_only(self):
        result = bridge_supply([cand()], quota_budget_units=10000)
        self.assertEqual(len(result["queue"]), 1)
        entry = result["queue"][0]
        self.assertEqual(entry["status"], "awaiting_signed_authorisation")
        self.assertFalse(entry["approved"])
        self.assertFalse(entry["publisher_eligible"])
        self.assertFalse(result["publisher_eligible"])

    def test_fail_closed_gates(self):
        cases = [
            cand(media_qa={"passed": False, "failures": ["black"]}),
            cand(originality={"passed": False, "blocked": True}),
            cand(copyright_attestation=None),
            cand(approved=True),
            cand(lane="trending_topics"),
            cand(lane="science_explained"),  # factual, no sources
        ]
        result = bridge_supply(cases, quota_budget_units=100000)
        self.assertEqual(result["queue"], [])
        self.assertEqual(len(result["rejected"]), len(cases))

    def test_factual_with_sources_admitted(self):
        result = bridge_supply(
            [cand(lane="science_explained", title="Why the sky is blue",
                  premise="Air scatters blue light most",
                  sources=[{"title": "source"}])],
            quota_budget_units=10000)
        self.assertEqual(len(result["queue"]), 1)

    def test_dedupe_vs_history_and_queue(self):
        history = [{"title": "Earth stops spinning at noon",
                    "premise": "old", "fingerprint": "abc"}]
        result = bridge_supply([cand()], history,
                               quota_budget_units=10000)
        self.assertEqual(result["queue"], [])
        dup = bridge_supply([cand(), cand()], quota_budget_units=10000)
        self.assertEqual(len(dup["queue"]), 1)
        self.assertEqual(len(dup["rejected"]), 1)

    def test_quota_and_cap_defer_never_queue(self):
        two = [cand(), cand(title="Gravity halves tomorrow",
                            premise="Jumping clears rooftops")]
        result = bridge_supply(two, quota_budget_units=1600)
        self.assertEqual(len(result["queue"]), 1)
        self.assertEqual(len(result["deferred"]), 1)
        capped = bridge_supply(two, quota_budget_units=100000, max_queue=1)
        self.assertEqual(len(capped["queue"]), 1)
        self.assertEqual(len(capped["deferred"]), 1)
        zero = bridge_supply(two, quota_budget_units=0)
        self.assertEqual(zero["queue"], [])

    def test_write_queue_atomic(self):
        result = bridge_supply([cand()], quota_budget_units=10000)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_queue_atomic(Path(tmp) / "q.json", result)
            loaded = json.loads(path.read_text())
            self.assertFalse(loaded["publisher_eligible"])
            with self.assertRaises(ValueError):
                write_queue_atomic(Path(tmp) / "bad.json",
                                   {"publisher_eligible": True})


if __name__ == "__main__":
    unittest.main()


class TestQueuePreservesManifestEvidence(unittest.TestCase):
    def test_gate_evidence_hash_and_duration_preserved(self):
        result = bridge_supply(
            [cand(content_sha256="b" * 64, duration_s=47)],
            quota_budget_units=10000)
        entry = result["queue"][0]
        self.assertEqual(entry["content_sha256"], "b" * 64)
        self.assertEqual(entry["duration_s"], 47)
        self.assertEqual(entry["gates"], {
            "media_qa": True, "originality": True,
            "copyright_attestation": True,
            "factual_sources": "not_applicable", "dedupe": True})

    def test_missing_artifact_identity_stays_missing(self):
        result = bridge_supply([cand()], quota_budget_units=10000)
        entry = result["queue"][0]
        self.assertIsNone(entry["content_sha256"])
        self.assertIsNone(entry["duration_s"])
        self.assertNotEqual(entry["duration_s"], entry["target_seconds"])

    def test_factual_lane_records_sources_gate_true(self):
        result = bridge_supply(
            [cand(lane="science_explained", title="Why the sky is blue",
                  premise="Air scatters blue light most",
                  sources=[{"title": "source"}])],
            quota_budget_units=10000)
        self.assertIs(result["queue"][0]["gates"]["factual_sources"], True)
