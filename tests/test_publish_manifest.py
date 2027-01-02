import unittest
from datetime import datetime, timedelta, timezone

from astra_v2.publish_manifest import (
    build_manifest, build_manifest_from_bridge_queue, verify_authorisation,
)

HASH = "a" * 64
NOW = datetime(2027, 1, 2, 12, 30, tzinfo=timezone.utc)


def short(pid="pkg-1", lane="what_if", **overrides):
    entry = {
        "package_id": pid,
        "kind": "short",
        "lane": lane,
        "content_sha256": HASH,
        "duration_s": 45,
        "gates": {
            "media_qa": True,
            "originality": True,
            "copyright_attestation": True,
            "factual_sources": True,
            "dedupe": True,
        },
    }
    entry.update(overrides)
    return entry


def long_video(pid="long-1", **overrides):
    entry = short(pid=pid, lane=None, kind="long", duration_s=615,
                  bridge_narration=True, rights_attestation=True,
                  chapters=["0:00 Hook", "1:00 Wish 1", "9:00 Finale"])
    entry.update(overrides)
    return entry


def authorisation(manifest, **overrides):
    auth = {
        "signer": "owner",
        "manifest_sha256": manifest["manifest_sha256"],
        "scope_package_ids": [p["package_id"] for p in manifest["packages"]],
        "expires_at": (NOW + timedelta(hours=12)).isoformat(),
        "revoked": False,
    }
    auth.update(overrides)
    return auth


class BuildManifestTests(unittest.TestCase):
    def test_admits_gate_complete_short_and_long(self):
        m = build_manifest([short(), long_video()], quota_budget_units=10000)
        self.assertEqual([p["package_id"] for p in m["packages"]],
                         ["pkg-1", "long-1"])
        self.assertEqual(m["status"], "awaiting_signed_authorisation")
        self.assertFalse(m["publisher_eligible"])
        self.assertTrue(all(not p["approved"] for p in m["packages"]))

    def test_missing_gate_evidence_fails_closed(self):
        entry = short()
        del entry["gates"]["originality"]
        m = build_manifest([entry], quota_budget_units=10000)
        self.assertEqual(m["packages"], [])
        self.assertIn("gate_not_passed:originality", m["rejected"][0]["reasons"])

    def test_retired_lane_and_near_static_rejected(self):
        m = build_manifest(
            [short("a", lane="money_business"),
             short("b", motion_qa={"near_static": True})],
            quota_budget_units=10000)
        reasons = [r["reasons"] for r in m["rejected"]]
        self.assertIn(["retired_lane:money_business"], reasons)
        self.assertIn(["motion_qa_near_static"], reasons)

    def test_long_form_needs_bridge_rights_chapters_duration(self):
        m = build_manifest(
            [long_video(bridge_narration=False, chapters=["0:00"], duration_s=300)],
            quota_budget_units=10000)
        reasons = m["rejected"][0]["reasons"]
        self.assertIn("long_missing_bridge_narration", reasons)
        self.assertIn("long_needs_at_least_3_chapters", reasons)
        self.assertIn("long_duration_outside_8_12min", reasons)

    def test_caps_and_quota_budget_are_fail_closed(self):
        entries = [short(f"p{i}", lane=f"lane{i}") for i in range(4)]
        m = build_manifest(entries, quota_budget_units=3200, shorts_cap=9)
        self.assertEqual(len(m["packages"]), 2)  # 2 x 1600 units
        self.assertIn("quota_budget_exceeded", m["rejected"][0]["reasons"])
        m2 = build_manifest([short("x"), short("y"), short("z")],
                            quota_budget_units=100000, per_lane_cap=2)
        self.assertEqual(len(m2["packages"]), 2)
        self.assertIn("lane_cap_reached:what_if", m2["rejected"][0]["reasons"])

    def test_duplicate_package_rejected(self):
        m = build_manifest([short(), short()], quota_budget_units=10000)
        self.assertEqual(len(m["packages"]), 1)
        self.assertIn("duplicate_package_id", m["rejected"][0]["reasons"])


class VerifyAuthorisationTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_manifest([short(), long_video()],
                                       quota_budget_units=10000)

    def test_exact_signed_manifest_is_ready_but_not_eligible(self):
        result = verify_authorisation(self.manifest,
                                      authorisation(self.manifest), now=NOW)
        self.assertTrue(result["ready_for_publisher"])
        self.assertFalse(result["publisher_eligible"])
        self.assertEqual(result["reasons"], [])

    def test_blanket_or_widened_scope_rejected(self):
        auth = authorisation(self.manifest,
                             scope_package_ids=["pkg-1", "long-1", "extra"])
        result = verify_authorisation(self.manifest, auth, now=NOW)
        self.assertFalse(result["ready_for_publisher"])
        self.assertIn("scope_not_exactly_manifest_packages", result["reasons"])

    def test_hash_mismatch_expired_revoked_rejected(self):
        for overrides, reason in [
            ({"manifest_sha256": "b" * 64}, "manifest_hash_mismatch"),
            ({"expires_at": (NOW - timedelta(hours=1)).isoformat()},
             "authorisation_expired"),
            ({"revoked": True}, "authorisation_revoked"),
            ({"signer": ""}, "missing_signer"),
        ]:
            result = verify_authorisation(
                self.manifest, authorisation(self.manifest, **overrides), now=NOW)
            self.assertFalse(result["ready_for_publisher"], overrides)
            self.assertIn(reason, result["reasons"])

    def test_no_authorisation_stays_awaiting(self):
        result = verify_authorisation(self.manifest, None, now=NOW)
        self.assertEqual(result["status"], "awaiting_signed_authorisation")


if __name__ == "__main__":
    unittest.main()


def bridge_entry(**overrides):
    entry = {
        "title": "Earth stops spinning at noon",
        "lane": "what_if",
        "fingerprint": "fp-1",
        "status": "awaiting_signed_authorisation",
        "approved": False,
        "publisher_eligible": False,
        "content_sha256": HASH,
        "duration_s": 45,
        "gates": {
            "media_qa": True,
            "originality": True,
            "copyright_attestation": True,
            "factual_sources": "not_applicable",
            "dedupe": True,
        },
    }
    entry.update(overrides)
    return entry


class BridgeQueueManifestTests(unittest.TestCase):
    def test_admits_awaiting_gate_complete_queue_entry(self):
        m = build_manifest_from_bridge_queue(
            {"queue": [bridge_entry()], "publisher_eligible": False},
            quota_budget_units=10000)
        self.assertEqual([p["package_id"] for p in m["packages"]], ["fp-1"])
        self.assertEqual(m["status"], "awaiting_signed_authorisation")
        self.assertFalse(m["publisher_eligible"])

    def test_missing_hash_or_duration_fails_closed(self):
        for over in ({"content_sha256": None}, {"duration_s": None},
                     {"gates": None}):
            m = build_manifest_from_bridge_queue(
                {"queue": [bridge_entry(**over)],
                 "publisher_eligible": False},
                quota_budget_units=10000)
            self.assertEqual(m["packages"], [], over)
            self.assertTrue(m["rejected"][0]["reasons"], over)

    def test_approved_or_eligible_queue_entry_rejected_by_name(self):
        for over in ({"approved": True}, {"publisher_eligible": True},
                     {"status": "approved"}):
            m = build_manifest_from_bridge_queue(
                {"queue": [bridge_entry(**over)],
                 "publisher_eligible": False},
                quota_budget_units=10000)
            self.assertEqual(m["packages"], [], over)
            self.assertTrue(m["rejected"], over)

    def test_publisher_eligible_bridge_result_admits_nothing(self):
        m = build_manifest_from_bridge_queue(
            {"queue": [bridge_entry()], "publisher_eligible": True},
            quota_budget_units=10000)
        self.assertEqual(m["packages"], [])
        self.assertIn("bridge_result_publisher_eligible",
                      m["rejected"][0]["reasons"])

    def test_near_static_motion_qa_rejected(self):
        m = build_manifest_from_bridge_queue(
            {"queue": [bridge_entry(motion_qa={"near_static": True})],
             "publisher_eligible": False},
            quota_budget_units=10000)
        self.assertEqual(m["packages"], [])


class PublisherReverifyTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_manifest([short(), long_video()],
                                       quota_budget_units=10000)
        self.auth = authorisation(self.manifest)

    def reverify(self, **overrides):
        kwargs = dict(package_id="pkg-1", actual_content_sha256=HASH,
                      quota_remaining_units=10000,
                      kill_switch_engaged=False, now=NOW)
        kwargs.update(overrides)
        from astra_v2.publish_manifest import publisher_reverify
        return publisher_reverify(self.manifest, self.auth, **kwargs)

    def test_valid_package_may_publish(self):
        result = self.reverify()
        self.assertTrue(result["may_publish"], result)
        self.assertFalse(result["publisher_eligible"])

    def test_safe_defaults_block(self):
        from astra_v2.publish_manifest import publisher_reverify
        result = publisher_reverify(self.manifest, self.auth,
                                    package_id="pkg-1",
                                    actual_content_sha256=HASH, now=NOW)
        self.assertFalse(result["may_publish"])
        self.assertIn("kill_switch_engaged", result["reasons"])
        self.assertIn("quota_insufficient", result["reasons"])

    def test_tampered_manifest_and_wrong_bytes_block(self):
        self.manifest["packages"][0]["content_sha256"] = "b" * 64
        result = self.reverify()
        self.assertFalse(result["may_publish"])
        self.assertIn("manifest_hash_tampered_or_stale", result["reasons"])
        self.assertIn("content_hash_mismatch", result["reasons"])

    def test_unknown_duplicate_and_expired_block(self):
        self.assertIn("package_not_in_manifest",
                      self.reverify(package_id="nope")["reasons"])
        self.assertIn("already_published",
                      self.reverify(already_published_package_ids=["pkg-1"])["reasons"])
        self.auth["revoked"] = True
        result = self.reverify()
        self.assertFalse(result["may_publish"])
        self.assertIn("authorisation:authorisation_revoked", result["reasons"])


class PreflightManifestPackagesTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_manifest([short(), long_video()],
                                       quota_budget_units=10000)
        self.auth = authorisation(self.manifest)

    def preflight(self, **overrides):
        kwargs = dict(
            actual_content_sha256_by_package={"pkg-1": HASH, "long-1": HASH},
            quota_remaining_units=10000,
            kill_switch_engaged=False, now=NOW)
        kwargs.update(overrides)
        from astra_v2.publish_manifest import preflight_manifest_packages
        return preflight_manifest_packages(self.manifest, self.auth, **kwargs)

    def test_all_packages_may_publish_and_quota_simulated(self):
        result = self.preflight()
        self.assertTrue(result["report_only"])
        self.assertFalse(result["publisher_eligible"])
        self.assertEqual(result["may_publish_package_ids"],
                         ["pkg-1", "long-1"])
        self.assertEqual(result["blocked_package_ids"], [])
        self.assertEqual(result["quota_remaining_units_after"], 10000 - 3200)

    def test_safe_defaults_block_everything(self):
        from astra_v2.publish_manifest import preflight_manifest_packages
        result = preflight_manifest_packages(self.manifest, self.auth, now=NOW)
        self.assertEqual(result["may_publish_package_ids"], [])
        self.assertEqual(result["blocked_package_ids"], ["pkg-1", "long-1"])
        for verdict in result["verdicts"]:
            self.assertIn("kill_switch_engaged", verdict["reasons"])
            self.assertIn("content_hash_mismatch", verdict["reasons"])

    def test_quota_exhaustion_visible_mid_batch(self):
        result = self.preflight(quota_remaining_units=1600)
        self.assertEqual(result["may_publish_package_ids"], ["pkg-1"])
        self.assertEqual(result["blocked_package_ids"], ["long-1"])
        self.assertIn("quota_insufficient", result["verdicts"][1]["reasons"])
        self.assertEqual(result["quota_remaining_units_after"], 0)

    def test_already_published_and_wrong_bytes_block_named(self):
        result = self.preflight(
            actual_content_sha256_by_package={"pkg-1": "b" * 64,
                                              "long-1": HASH},
            already_published_package_ids=["long-1"])
        self.assertEqual(result["may_publish_package_ids"], [])
        self.assertIn("content_hash_mismatch", result["verdicts"][0]["reasons"])
        self.assertIn("already_published", result["verdicts"][1]["reasons"])
