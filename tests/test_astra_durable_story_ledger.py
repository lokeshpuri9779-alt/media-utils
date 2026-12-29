import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

from astra_v2.story_ledger import StoryLedgerError, archive_fingerprints, archive_lifecycle_record, read_ledger


FP_A = "a" * 64
FP_B = "b" * 64


class DurableStoryLedgerTests(unittest.TestCase):
    def test_archive_is_durable_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            archive_fingerprints(path, [FP_A])
            archive_fingerprints(path, [FP_A, FP_B])
            self.assertEqual(read_ledger(path)["archived"], [FP_A, FP_B])

    def test_existing_archive_is_never_dropped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            path.write_text(json.dumps({"version": 1, "archived": [FP_A]}), encoding="utf-8")
            archive_fingerprints(path, [FP_B])
            self.assertEqual(read_ledger(path)["archived"], [FP_A, FP_B])

    def test_corrupt_ledger_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(StoryLedgerError, "unreadable"):
                archive_fingerprints(path, [FP_A])
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")

    def test_invalid_fingerprint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            with self.assertRaisesRegex(StoryLedgerError, "invalid_fingerprint"):
                archive_fingerprints(path, ["not-a-sha256"])
            self.assertFalse(path.exists())


    def test_episode_planner_excludes_archived_fingerprint_after_restart(self):
        from astra_v2.episode_planner import fingerprint, plan_episode_with_ledger

        scenes = [
            {"cause": "Gate jams", "action": "Inspect hinge", "consequence": "Pin bent"},
            {"cause": "Pin bent", "action": "Straighten pin", "consequence": "Hinge moves"},
            {"cause": "Hinge moves", "action": "Open gate", "consequence": "Village passes"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            archive_fingerprints(path, [fingerprint({"scenes": scenes})])
            with self.assertRaisesRegex(ValueError, "already_used"):
                plan_episode_with_ledger("village", 2, scenes, path)

    def test_episode_planner_fails_closed_if_ledger_corrupt(self):
        from astra_v2.episode_planner import plan_episode_with_ledger

        scenes = [
            {"cause": "Gate jams", "action": "Inspect hinge", "consequence": "Pin bent"},
            {"cause": "Pin bent", "action": "Straighten pin", "consequence": "Hinge moves"},
            {"cause": "Hinge moves", "action": "Open gate", "consequence": "Village passes"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ledger_unavailable"):
                plan_episode_with_ledger("village", 2, scenes, path)


    def test_only_explicit_consumed_lifecycle_states_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            with self.assertRaisesRegex(StoryLedgerError, "not_archivable"):
                archive_lifecycle_record(path, {"plot_fingerprint": FP_A}, "draft")
            self.assertFalse(path.exists())
            archive_lifecycle_record(path, {"plot_fingerprint": FP_A}, "reserved")
            self.assertEqual(read_ledger(path)["archived"], [FP_A])

    def test_lifecycle_archival_rejects_missing_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            with self.assertRaisesRegex(StoryLedgerError, "fingerprint_missing"):
                archive_lifecycle_record(path, {}, "published")

    def test_invalid_existing_archive_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            original = json.dumps({"version": 1, "archived": ["not-a-sha256"]})
            path.write_text(original, encoding="utf-8")
            with self.assertRaisesRegex(StoryLedgerError, "invalid_archive"):
                archive_fingerprints(path, [FP_A])
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_parallel_archival_does_not_lose_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            fingerprints = [format(index, "064x") for index in range(32)]
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda fp: archive_fingerprints(path, [fp]), fingerprints))
            self.assertEqual(set(read_ledger(path)["archived"]), set(fingerprints))

    def test_publisher_record_identity_roundtrip_blocks_reuse(self):
        from astra_v2.episode_planner import plan_episode, plan_episode_with_ledger

        scenes = [
            {"cause": "Bell cracks", "action": "Find brass", "consequence": "Metal acquired"},
            {"cause": "Metal acquired", "action": "Repair bell", "consequence": "Bell rings"},
            {"cause": "Bell rings", "action": "Call neighbors", "consequence": "Town gathers"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            proposal = plan_episode("bell-town", 1, scenes)
            publisher_record = {"content_id": "episode-1", "plot_fingerprint": proposal["plot_fingerprint"]}
            archive_lifecycle_record(path, publisher_record, "published")
            with self.assertRaisesRegex(ValueError, "already_used"):
                plan_episode_with_ledger("bell-town", 2, scenes, path)
            self.assertFalse(proposal["production_ready"])

    def test_memory_archive_is_not_lost_when_disk_archive_is_empty(self):
        from astra_v2.episode_planner import fingerprint, plan_episode_with_ledger
        scenes = [
            {"cause": "Door sticks", "action": "Check frame", "consequence": "Warp discovered"},
            {"cause": "Warp discovered", "action": "Plane wood", "consequence": "Frame aligns"},
            {"cause": "Frame aligns", "action": "Open door", "consequence": "Room accessible"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            previous = fingerprint({"scenes": scenes})
            with self.assertRaisesRegex(ValueError, "already_used"):
                plan_episode_with_ledger("repair-room", 2, scenes, path, state={
                    "fingerprint_ledger": {"archived": [previous]}
                })

    def test_invalid_memory_archive_fails_closed(self):
        from astra_v2.episode_planner import plan_episode_with_ledger
        scenes = [
            {"cause": "Rain starts", "action": "Find shelter", "consequence": "Tent found"},
            {"cause": "Tent found", "action": "Raise tent", "consequence": "Cover ready"},
            {"cause": "Cover ready", "action": "Enter tent", "consequence": "Dry inside"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "invalid_state"):
                plan_episode_with_ledger("rain-camp", 1, scenes, Path(directory) / "ledger.json", state={
                    "fingerprint_ledger": {"archived": ["broken"]}
                })

    def test_separate_processes_preserve_all_fingerprints(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            script = (
                "import sys; from astra_v2.story_ledger import archive_fingerprints; "
                "archive_fingerprints(sys.argv[1], [sys.argv[2]])"
            )
            fingerprints = [format(index + 100, "064x") for index in range(12)]
            processes = [
                subprocess.Popen([sys.executable, "-c", script, str(path), fp])
                for fp in fingerprints
            ]
            for process in processes:
                self.assertEqual(process.wait(timeout=20), 0)
            self.assertEqual(set(read_ledger(path)["archived"]), set(fingerprints))

    def test_source_production_fingerprint_is_checked_separately(self):
        from astra_v2.episode_planner import plan_episode_with_ledger
        scenes = [
            {"cause": "Storm arrives", "action": "Find rope", "consequence": "Rope secured"},
            {"cause": "Rope secured", "action": "Tie boat", "consequence": "Boat stays"},
            {"cause": "Boat stays", "action": "Wait safely", "consequence": "Storm passes"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story-ledger.json"
            archive_fingerprints(path, [FP_A])
            with self.assertRaisesRegex(ValueError, "already_used"):
                plan_episode_with_ledger("harbor", 1, scenes, path, source_plot_fingerprint=FP_A)
            proposal = plan_episode_with_ledger("harbor", 1, scenes, path, source_plot_fingerprint=FP_B)
            self.assertEqual(proposal["source_plot_fingerprint"], FP_B)
            self.assertNotEqual(proposal["plot_fingerprint"], FP_B)
            self.assertFalse(proposal["production_ready"])

    def test_invalid_source_fingerprint_is_rejected(self):
        from astra_v2.episode_planner import plan_episode
        scenes = [
            {"cause": "Wind rises", "action": "Close shutters", "consequence": "House safe"},
            {"cause": "House safe", "action": "Light lantern", "consequence": "Room bright"},
            {"cause": "Room bright", "action": "Read story", "consequence": "Night passes"},
        ]
        with self.assertRaisesRegex(ValueError, "invalid_source_plot_fingerprint"):
            plan_episode("wind-house", 1, scenes, source_plot_fingerprint="invalid")

    def test_story_forge_bridge_preserves_production_identity(self):
        from astra_v2.story_forge import propose_episode_from_story, plot_fingerprint
        story = {"content_id": "sample-forge-1",
                 "story_beats": [
                     {"speech": "Bridge breaks", "headline": "Problem", "label": "Bridge down"},
                     {"speech": "Team finds timber", "headline": "Plan", "label": "Materials ready"},
                     {"speech": "Team repairs bridge", "headline": "Repair", "label": "Bridge open"},
                 ]}
        story["plot_fingerprint"] = plot_fingerprint([(beat.get("headline", ""), beat["speech"], "", beat.get("label", "")) for beat in story["story_beats"]])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            proposal = propose_episode_from_story(story, "bridge-series", 1, ledger_path=path)
            self.assertEqual(proposal["source_plot_fingerprint"], story["plot_fingerprint"])
            self.assertEqual(proposal["source_content_id"], "sample-forge-1")
            self.assertFalse(proposal["production_ready"])
            archive_fingerprints(path, [story["plot_fingerprint"]])
            with self.assertRaisesRegex(ValueError, "already_used"):
                propose_episode_from_story(story, "bridge-series", 2, ledger_path=path)

    def test_story_forge_bridge_requires_production_identity(self):
        from astra_v2.story_forge import propose_episode_from_story
        story = {"content_id": "missing-fingerprint", "story_beats": [
            {"speech": "A boat drifts"},
            {"speech": "A rope is found"},
            {"speech": "The boat is secured"},
        ]}
        with self.assertRaisesRegex(ValueError, "source_fingerprint_required"):
            propose_episode_from_story(story, "boat-series", 1)

    def test_story_forge_rejects_substituted_fingerprint(self):
        from astra_v2.story_forge import propose_episode_from_story
        story = {"plot_fingerprint": FP_A, "story_beats": [
            {"speech": "A fox loses a map"},
            {"speech": "A rabbit finds a trail"},
            {"speech": "They return safely"},
        ]}
        with self.assertRaisesRegex(ValueError, "source_fingerprint_mismatch"):
            propose_episode_from_story(story, "fox-trail", 1)

    def test_invalid_utf8_ledger_fails_closed_without_overwrite(self):
        from astra_v2.story_ledger import read_ledger, StoryLedgerError
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            corrupted = b"\\xff\\xfe\\x00"
            path.write_bytes(corrupted)
            with self.assertRaisesRegex(StoryLedgerError, "story_ledger_unreadable"):
                read_ledger(path)
            with self.assertRaises(StoryLedgerError):
                archive_fingerprints(path, [FP_A])
            self.assertEqual(path.read_bytes(), corrupted)

    def test_committed_state_migration_only_imports_lifecycle_records(self):
        from astra_v2.story_ledger import archive_committed_state
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            state = {"reserved": {"r": {"plot_fingerprint": FP_A}},
                     "pending": {"v": {"plot_fingerprint": FP_B}},
                     "published": {"p": {"plot_fingerprint": FP_A}},
                     "drafts": {"d": {"plot_fingerprint": "c" * 64}}}
            result = archive_committed_state(path, state)
            self.assertEqual(result["archived"], sorted([FP_A, FP_B]))
            bad = {"published": {"p": {"plot_fingerprint": ""}}}
            with self.assertRaisesRegex(StoryLedgerError, "fingerprint_missing"):
                archive_committed_state(path, bad)
            self.assertEqual(read_ledger(path)["archived"], sorted([FP_A, FP_B]))

    def test_conflicting_lifecycle_fingerprint_aliases_fail_closed(self):
        from astra_v2.story_ledger import archive_lifecycle_record
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            with self.assertRaisesRegex(StoryLedgerError, "fingerprint_conflict"):
                archive_lifecycle_record(path, {"plot_fingerprint": FP_A, "plot_hash": FP_B}, "reserved")
            self.assertFalse(path.exists())
            result = archive_lifecycle_record(path, {"plot_fingerprint": FP_A, "plot_hash": FP_A}, "reserved")
            self.assertEqual(result["archived"], [FP_A])

    def test_publisher_migration_rejects_conflicting_aliases_atomically(self):
        from astra_v2.story_ledger import archive_committed_state
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            archive_fingerprints(path, [FP_A])
            state = {"reserved": {"first": {"plot_fingerprint": FP_B}},
                     "published": {"bad": {"plot_fingerprint": FP_A, "plot_hash": FP_B}}}
            with self.assertRaisesRegex(StoryLedgerError, "fingerprint_conflict"):
                archive_committed_state(path, state)
            self.assertEqual(read_ledger(path)["archived"], [FP_A])

    def test_migration_readiness_audit_reports_legacy_gaps_without_writes(self):
        from astra_v2.story_ledger import audit_committed_state
        state = {"reserved": {"r": {"plot_fingerprint": FP_A}},
                 "pending": {"p": {"plot_fingerprint": ""}},
                 "published": {"v": {"plot_fingerprint": FP_B, "plot_hash": FP_A}},
                 "drafts": {"d": {"plot_fingerprint": FP_A}}}
        result = audit_committed_state(state)
        self.assertEqual(result["records"], 3)
        self.assertEqual(result["valid"], 1)
        self.assertEqual(result["missing"], 1)
        self.assertEqual(result["conflicting"], 1)
        self.assertFalse(result["ready"])
        self.assertEqual(state["pending"]["p"]["plot_fingerprint"], "")

    def test_reconstructs_malformed_legacy_hash_from_complete_story_beats(self):
        import hashlib
        import re
        from astra_v2.story_ledger import (
            audit_committed_state, migrate_valid_fingerprints,
            repair_reconstructable_legacy_fingerprints,
        )
        beats = [
            {"speech": "A storm flooded the old railway crossing beside Otter's village."},
            {"speech": "She watched the water rise against a fallen branch tangled in the signal cable."},
            {"speech": "The cable was still attached to the old warning mechanism."},
            {"speech": "She lifted a red lantern and waved until the pilot stopped short."},
        ]
        narration = " ".join(beat["speech"] for beat in beats).casefold()
        normalized = " ".join(re.sub(r"[^a-z0-9 ]", " ", narration).split())
        expected = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        state = {"reserved": {"legacy": {
            "plot_fingerprint": "flooded_railway_crossing_branch_signal_cable_bell_lantern_rescue",
            "story_beats": beats,
        }}}
        self.assertEqual(repair_reconstructable_legacy_fingerprints(state), 1)
        self.assertEqual(state["reserved"]["legacy"]["plot_fingerprint"], expected)
        self.assertEqual(audit_committed_state(state)["valid"], 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            result = migrate_valid_fingerprints(path, state)
            self.assertEqual(result["archive"]["archived"], [expected])

    def test_does_not_repair_malformed_hash_without_complete_narration(self):
        from astra_v2.story_ledger import (
            StoryLedgerError, migrate_valid_fingerprints,
            repair_reconstructable_legacy_fingerprints,
        )
        state = {"reserved": {"legacy": {
            "plot_fingerprint": "not-a-sha256",
            "story_beats": [{"speech": "Only one beat"}],
        }}}
        self.assertEqual(repair_reconstructable_legacy_fingerprints(state), 0)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(StoryLedgerError, "history_untrusted"):
                migrate_valid_fingerprints(Path(directory) / "ledger.json", state)

    def test_legacy_migration_imports_valid_only_and_reports_missing(self):
        from astra_v2.story_ledger import migrate_valid_fingerprints
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            state = {"reserved": {"a": {"plot_fingerprint": FP_A},
                                  "legacy": {"plot_fingerprint": ""}},
                     "published": {"p": {"plot_fingerprint": FP_B}}}
            result = migrate_valid_fingerprints(path, state)
            self.assertEqual(result["archive"]["archived"], sorted([FP_A, FP_B]))
            self.assertEqual(result["coverage"]["missing"], 1)
            self.assertFalse(result["complete"])
            with self.assertRaisesRegex(StoryLedgerError, "history_untrusted"):
                migrate_valid_fingerprints(path, {"published": {
                    "bad": {"plot_fingerprint": FP_A, "plot_hash": FP_B}}})
            self.assertEqual(read_ledger(path)["archived"], sorted([FP_A, FP_B]))

    def test_archive_survives_simulated_runner_restart(self):
        from astra_v2.story_ledger import migrate_valid_fingerprints
        from astra_v2.episode_planner import plan_episode_with_ledger
        scenes = [
            {"cause": "Rain starts", "action": "Find shelter", "consequence": "Group is dry"},
            {"cause": "Group is dry", "action": "Build a fire", "consequence": "Group is warm"},
            {"cause": "Group is warm", "action": "Wait for dawn", "consequence": "Sun returns"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            runner_a = Path(directory) / "runner-a"
            runner_b = Path(directory) / "runner-b"
            runner_a.mkdir()
            runner_b.mkdir()
            original = runner_a / "astra_story_fingerprints.json"
            state = {"reserved": {"r": {"plot_fingerprint": FP_A}},
                     "published": {"old": {"plot_fingerprint": ""}}}
            first = migrate_valid_fingerprints(original, state)
            self.assertFalse(first["complete"])
            # Simulate persisting the archive in the state branch and restoring
            # it into a completely separate ephemeral Actions workspace.
            restored = runner_b / original.name
            restored.write_bytes(original.read_bytes())
            with self.assertRaisesRegex(ValueError, "already_used"):
                plan_episode_with_ledger("rain-series", 1, scenes, restored,
                                         source_plot_fingerprint=FP_A)
            self.assertEqual(read_ledger(restored)["archived"], [FP_A])

    def test_restored_archive_requires_all_known_committed_hashes(self):
        from astra_v2.story_ledger import verify_restored_archive
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            state = {"reserved": {"a": {"plot_fingerprint": FP_A}},
                     "published": {"b": {"plot_fingerprint": FP_B},
                                   "old": {"plot_fingerprint": ""}}}
            with self.assertRaisesRegex(StoryLedgerError, "restore_missing"):
                verify_restored_archive(path, state)
            archive_fingerprints(path, [FP_A])
            with self.assertRaisesRegex(StoryLedgerError, "restore_incomplete"):
                verify_restored_archive(path, state)
            archive_fingerprints(path, [FP_B])
            result = verify_restored_archive(path, state)
            self.assertTrue(result["verified"])
            self.assertEqual(result["coverage"]["missing"], 1)
