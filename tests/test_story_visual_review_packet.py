"""Data-only semantic inspection evidence: NEVER a publication-approval test."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astra_v2.story_visual_review_packet import snapshot, build_packet, write_packet


def original_story():
    return {
        "content_id": "test-short-1", "genre": "fiction",
        "kind": "authored_causal_story", "production_ready": True,
        "title": "The Fox and the Clock",
        "story_beats": [
            {"speech": "The fox notices the clock has stopped.",
             "visual_prompt": "A red fox inspects an unmoving clock.",
             "visual": "clock", "story_beat": "reveal"},
            {"speech": "The fox reaches for the broken key.",
             "visual_prompt": "The fox picks up a tiny brass key.",
             "visual": "door", "story_beat": "build"},
        ],
    }


def evidence(story, digest="a" * 64):
    shots = [
        {"shot": 1, "status": "composited", "pixel_changed": True},
        {"shot": 2, "status": "composited", "pixel_changed": True},
    ]
    receipt = {"content_id": story["content_id"], "shot_count": 2,
               "shots": shots, "video_sha256": digest, "composited_shots": 2,
               "asset_coverage_status": "full"}
    manifest = {"source_mp4_sha256": digest, "contact_sheet_sha256": "b" * 64,
                "sample_count": 4,
                "sample_times_seconds": [0.2, 0.6, 1.0, 1.4],
                "semantic_quality": "not_verified", "publication_approval": False}
    return receipt, manifest


class StoryVisualReviewPacketTests(unittest.TestCase):
    def test_storyboard_is_immutable_and_links_mp4_not_false_approval(self):
        story = original_story()
        plan = [
            {"story_subject": "fox", "story_action": "look", "story_environment": "forest"},
            {"story_subject": "fox", "story_action": "pick", "story_environment": "forest"},
        ]
        source = snapshot(story, plan)
        story["story_beats"][0]["speech"] = "Changed AFTER render began."
        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["story_beat_count"], 2)
        self.assertEqual(packet["rendered_shot_count"], 2)
        self.assertEqual(packet["beats"][1]["planned_action"], "pick")
        self.assertEqual(packet["beats"][0]["asset_shot_status"], "composited")
        self.assertIn("notices the clock", packet["beats"][0]["speech"])
        self.assertNotIn("Changed AFTER", str(packet))
        self.assertEqual(packet["sample_alignment"], "not_established")
        self.assertEqual(packet["semantic_quality"], "not_verified")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])
        for beat in packet["beats"]:
            self.assertEqual(beat["narrated_action_visible"], "not_verified")
            self.assertEqual(beat["character_visible"], "not_verified")

    def test_background_reuse_diagnostics_reach_human_review_packet(self):
        story = original_story()
        source = snapshot(story)
        receipt, manifest = evidence(source)
        digest = "d" * 64
        for shot in receipt["shots"]:
            shot["asset"] = {"id": "same-bg", "sha256": digest}
        packet = build_packet(source, receipt, manifest)
        reuse = packet["background_reuse_diagnostics"]
        self.assertEqual(reuse["status"], "aligned_shot_order")
        self.assertEqual(reuse["shots_with_hash_verified_background"], 2)
        self.assertEqual(reuse["unique_background_asset_hashes"], 1)
        self.assertEqual(reuse["reused_background_shots"], 1)
        self.assertEqual(reuse["adjacent_repeated_backgrounds"], 1)
        self.assertIn("different depicted content", reuse["interpretation"])
        self.assertEqual(packet["review_status"], "pending_independent_visual_inspection")
        self.assertFalse(packet["publication_approval"])

    def test_decoded_frame_reuse_diagnostics_validate_sample_manifest(self):
        story = original_story()
        source = snapshot(story)
        receipt, manifest = evidence(source)
        hashes = ["a" * 64, "a" * 64, "b" * 64, "a" * 64]
        manifest["samples"] = [{
            "index": index,
            "requested_time_seconds": timestamp,
            "decoded_time_seconds": timestamp + 0.01,
            "width": 720,
            "height": 1280,
            "decoded_rgb_sha256": digest,
        } for index, (timestamp, digest) in enumerate(
            zip(manifest["sample_times_seconds"], hashes), 1)]
        packet = build_packet(source, receipt, manifest)
        diagnostics = packet["decoded_frame_reuse_diagnostics"]
        self.assertEqual(diagnostics["status"], "sample_manifest_validated")
        self.assertEqual(diagnostics["sample_count"], 4)
        self.assertEqual(diagnostics["unique_decoded_frame_hashes"], 2)
        self.assertEqual(diagnostics["repeated_decoded_frames"], 2)
        self.assertEqual(diagnostics["adjacent_repeated_decoded_frames"], 1)
        self.assertIn("sampled timestamps only", diagnostics["interpretation"])
        self.assertFalse(packet["publication_approval"])

        manifest["samples"][1]["index"] = 1
        invalid_packet = build_packet(source, receipt, manifest)
        invalid = invalid_packet["decoded_frame_reuse_diagnostics"]
        self.assertEqual(invalid["status"], "not_aligned")
        self.assertEqual(invalid["sample_count"], 0)
        self.assertEqual(invalid["repeated_decoded_frames"], 0)
        self.assertFalse(invalid_packet["publication_approval"])

        manifest["samples"][1]["index"] = 2
        manifest["samples"][0]["decoded_time_seconds"] = (
            manifest["samples"][0]["requested_time_seconds"] - 0.1)
        early_frame_packet = build_packet(source, receipt, manifest)
        self.assertEqual(
            early_frame_packet["decoded_frame_reuse_diagnostics"]["status"],
            "not_aligned")
        self.assertFalse(early_frame_packet["publication_approval"])

    def test_decoded_frame_reuse_diagnostics_are_optional_for_legacy_manifests(self):
        story = original_story()
        source = snapshot(story)
        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        diagnostics = packet["decoded_frame_reuse_diagnostics"]
        self.assertEqual(diagnostics["status"], "not_available")
        self.assertEqual(diagnostics["sample_count"], 0)
        self.assertFalse(packet["publication_approval"])

    def test_background_reuse_is_not_inferred_when_shot_order_is_invalid(self):
        story = original_story()
        source = snapshot(story)
        receipt, manifest = evidence(source)
        digest = "e" * 64
        for shot in receipt["shots"]:
            shot["asset"] = {"id": "same-bg", "sha256": digest}
        receipt["shots"][1]["shot"] = 1
        packet = build_packet(source, receipt, manifest)
        reuse = packet["background_reuse_diagnostics"]
        self.assertEqual(reuse["status"], "not_aligned")
        self.assertEqual(reuse["shots_with_hash_verified_background"], 0)
        self.assertEqual(reuse["unique_background_asset_hashes"], 0)
        self.assertEqual(reuse["adjacent_repeated_backgrounds"], 0)
        self.assertFalse(packet["publication_approval"])

    def test_scene_asset_evidence_is_reported_per_beat_with_bounded_provenance(self):
        story = original_story()
        story["story_beats"][0]["story_environment"] = "forest"
        story["story_beats"][0]["story_props"] = ["brass-key", "stopped-clock"]
        plan = [
            {"story_subject": "fox", "story_environment": "forest",
             "story_props": ["brass-key", "stopped-clock"]},
            {"story_subject": "fox", "story_environment": "cabin"},
        ]
        source = snapshot(story, plan)
        receipt, manifest = evidence(source)
        receipt["shots"][0].update({
            "scene": "forest", "scene_source": "story_environment",
            "matched_term": "forest", "pixel_changed": True,
            "asset": {
                "id": "forest-bg-01", "path": "art/forest.png",
                "sha256": "c" * 64, "license": "CC0",
                "source": "verified-pack", "artist": "Example",
            },
        })
        packet = build_packet(source, receipt, manifest)
        evidence_row = packet["beats"][0]["scene_asset_evidence"]
        self.assertEqual(evidence_row["scene"], "forest")
        self.assertEqual(evidence_row["compositor_status"], "composited")
        self.assertTrue(evidence_row["pixel_changed"])
        self.assertEqual(evidence_row["asset"]["id"], "forest-bg-01")
        self.assertTrue(evidence_row["asset"]["hash_verified_format"])
        self.assertEqual(packet["beats"][1]["scene_asset_evidence"]["asset"], None)
        self.assertIn("not proof of semantic scene match",
                      evidence_row["evidence_scope"])
        scene_review = packet["beats"][0]["scene_visual_evidence"]
        self.assertEqual(scene_review["environment"]["status"], "metadata_match")
        self.assertEqual(scene_review["environment"]["visual_match"], "not_verified")
        self.assertEqual(scene_review["props"]["authored"], ["brass-key", "stopped-clock"])
        self.assertEqual(scene_review["props"]["status"], "metadata_match")
        self.assertEqual(scene_review["props"]["visual_match"], "not_verified")
        self.assertEqual(packet["beats"][1]["scene_visual_evidence"]["props"]["status"],
                         "not_declared")
        self.assertFalse(packet["publication_approval"])

    def test_props_metadata_is_bounded_and_invalid_lists_never_match(self):
        story = original_story()
        story["story_beats"][0]["story_props"] = ["brass-key", "stopped-clock"]
        plan = [{"story_props": ["brass-key", "stopped-clock"]}, {}]
        source = snapshot(story, plan)
        self.assertEqual(source["beats"][0]["authored_props_status"], "declared")
        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        props = packet["beats"][0]["scene_visual_evidence"]["props"]
        self.assertEqual(props["status"], "metadata_match")
        self.assertEqual(props["visual_match"], "not_verified")
        self.assertFalse(packet["publication_approval"])

        story["story_beats"][0]["story_props"] = ["brass key", None]
        invalid = snapshot(story, plan)
        self.assertEqual(invalid["beats"][0]["authored_props_status"], "invalid_metadata")
        receipt, manifest = evidence(invalid)
        packet = build_packet(invalid, receipt, manifest)
        self.assertEqual(packet["beats"][0]["scene_visual_evidence"]["props"]["status"],
                         "invalid_metadata")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])

        story["story_beats"][0]["story_props"] = ["brass-key", "brass-key"]
        duplicates = snapshot(story, plan)
        self.assertEqual(duplicates["beats"][0]["authored_props_status"], "invalid_metadata")
        receipt, manifest = evidence(duplicates)
        packet = build_packet(duplicates, receipt, manifest)
        self.assertEqual(
            packet["beats"][0]["scene_visual_evidence"]["props"]["status"],
            "invalid_metadata")

        story["story_beats"][0]["story_props"] = ["brass-key"]
        duplicate_plan = [{"story_props": ["brass-key", "brass-key"]}, {}]
        planned_duplicates = snapshot(story, duplicate_plan)
        self.assertEqual(planned_duplicates["beats"][0]["planned_props_status"],
                         "invalid_metadata")
        receipt, manifest = evidence(planned_duplicates)
        packet = build_packet(planned_duplicates, receipt, manifest)
        self.assertEqual(
            packet["beats"][0]["scene_visual_evidence"]["props"]["status"],
            "invalid_metadata")

        story["story_beats"][0]["story_props"] = [f"prop-{i}" for i in range(25)]
        oversized = snapshot(story, plan)
        self.assertEqual(len(oversized["beats"][0]["authored_props"]), 24)
        self.assertEqual(oversized["beats"][0]["authored_props_status"], "invalid_metadata")

    def test_human_action_context_is_not_confused_with_generic_studio_motion(self):
        story = original_story()
        story["story_beats"][0]["story_human_actor"] = "mara"
        story["story_beats"][0]["story_human_action"] = "trace_cable"
        plan = [
            {"story_action": "idle", "story_human_actor": "mara",
             "story_human_action": "trace_cable"},
            {"story_action": "pick", "story_human_action": "pick_key"},
        ]
        source = snapshot(story, plan)
        rows = source["beats"]
        self.assertEqual(rows[0]["planned_action"], "idle")
        self.assertEqual(rows[0]["authored_human_action"], "trace_cable")
        self.assertEqual(rows[0]["planned_human_action"], "trace_cable")
        self.assertEqual(rows[0]["human_action_metadata_status"], "matched_in_metadata")
        self.assertEqual(rows[0]["visual_prompt_provenance"], "authored_visual_prompt")
        self.assertEqual(rows[1]["human_action_metadata_status"], "not_declared")
        plan[0]["story_human_action"] = "idle"
        mismatch = snapshot(story, plan)
        self.assertEqual(mismatch["beats"][0]["human_action_metadata_status"], "mismatch")
        del plan[0]["story_human_action"]
        missing = snapshot(story, plan)
        self.assertEqual(missing["beats"][0]["human_action_metadata_status"], "missing_in_plan")
        receipt, manifest = evidence(missing)
        packet = build_packet(missing, receipt, manifest)
        self.assertEqual(packet["beats"][0]["human_action_metadata_status"], "missing_in_plan")
        self.assertEqual(packet["semantic_quality"], "not_verified")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])

    def test_per_character_motion_cues_are_preserved_as_unverified_metadata(self):
        story = original_story()
        authored = {"owl": "run", "otter": "run"}
        story["story_beats"][0]["story_actor_actions"] = authored
        plan = [
            {"story_action": "run", "story_actor_actions": dict(authored)},
            {"story_action": "pick"},
        ]
        source = snapshot(story, plan)
        row = source["beats"][0]
        self.assertEqual(row["authored_actor_actions"], authored)
        self.assertEqual(row["planned_actor_actions"], authored)
        self.assertEqual(row["actor_action_metadata_status"], "matched_in_metadata")
        self.assertEqual(source["beats"][1]["actor_action_metadata_status"], "not_declared")

        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        reviewed = packet["beats"][0]
        self.assertEqual(reviewed["authored_actor_actions"], authored)
        self.assertEqual(reviewed["planned_actor_actions"], authored)
        self.assertEqual(reviewed["actor_action_metadata_status"], "matched_in_metadata")
        self.assertEqual(reviewed["narrated_action_visible"], "not_verified")
        self.assertEqual(packet["semantic_quality"], "not_verified")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])

        plan[0]["story_actor_actions"]["otter"] = "drift"
        mismatch = snapshot(story, plan)
        self.assertEqual(mismatch["beats"][0]["actor_action_metadata_status"], "mismatch")
        del plan[0]["story_actor_actions"]
        missing = snapshot(story, plan)
        self.assertEqual(missing["beats"][0]["actor_action_metadata_status"], "missing_in_plan")
        plan[0]["story_actor_actions"] = {"owl": "run", "otter": None}
        invalid = snapshot(story, plan)
        self.assertEqual(invalid["beats"][0]["actor_action_metadata_status"], "invalid_metadata")

    def test_approved_character_and_wardrobe_ids_reach_mp4_review_packet(self):
        story = original_story()
        contract = {
            "character_bible_id": "tomorrow-signal-mara-v1",
            "wardrobe_id": "mara-teal-jacket-v1",
        }
        story["story_beats"][0].update({
            "story_human_actor": "mara",
            "story_human_action": "trace_cable",
            "story_human_character": contract,
        })
        plan = [
            {"story_human_actor": "mara", "story_human_action": "trace_cable",
             "story_human_character": dict(contract), "story_action": "idle"},
            {"story_action": "pick"},
        ]
        source = snapshot(story, plan)
        beat = source["beats"][0]
        self.assertEqual(beat["authored_character_bible_id"],
                         "tomorrow-signal-mara-v1")
        self.assertEqual(beat["planned_character_bible_id"],
                         "tomorrow-signal-mara-v1")
        self.assertEqual(beat["authored_wardrobe_id"], "mara-teal-jacket-v1")
        self.assertEqual(beat["planned_wardrobe_id"], "mara-teal-jacket-v1")
        self.assertEqual(beat["character_contract_metadata_status"],
                         "matched_in_metadata")
        self.assertEqual(beat["planned_action"], "idle")
        self.assertEqual(beat["planned_human_action"], "trace_cable")

        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        reviewed = packet["beats"][0]
        self.assertEqual(reviewed["character_contract_metadata_status"],
                         "matched_in_metadata")
        self.assertEqual(reviewed["planned_wardrobe_id"], "mara-teal-jacket-v1")
        self.assertEqual(reviewed["character_visible"], "not_verified")
        self.assertEqual(reviewed["visual_inspection"]["character_identity"]["status"],
                         "pending")
        self.assertEqual(reviewed["visual_inspection"]["wardrobe_consistency"]["status"],
                         "pending")
        self.assertEqual(reviewed["visual_inspection"]["narrated_human_action"]["status"],
                         "pending")
        self.assertEqual(reviewed["visual_inspection"]["frame_alignment"],
                         "not_established")
        self.assertIsNone(reviewed["visual_inspection"]["review_frame"])
        self.assertEqual(packet["visual_inspection_protocol"]["mode"],
                         "human_review_required")
        self.assertFalse(packet["visual_inspection_protocol"]["automated_visual_verdict"])
        self.assertFalse(packet["publication_approval"])

        plan[0]["story_human_character"]["wardrobe_id"] = "unapproved-wardrobe"
        mismatch = snapshot(story, plan)
        self.assertEqual(mismatch["beats"][0]["character_contract_metadata_status"],
                         "mismatch")
        mismatch_receipt, mismatch_manifest = evidence(mismatch)
        mismatch_packet = build_packet(mismatch, mismatch_receipt, mismatch_manifest)
        self.assertEqual(
            mismatch_packet["beats"][0]["visual_inspection"]["character_identity"]["priority"],
            "high")
        self.assertEqual(
            mismatch_packet["beats"][0]["visual_inspection"]["wardrobe_consistency"]["priority"],
            "high")
        del plan[0]["story_human_character"]
        missing = snapshot(story, plan)
        self.assertEqual(missing["beats"][0]["character_contract_metadata_status"],
                         "missing_in_plan")
        plan[0]["story_human_character"] = {"character_bible_id": "only-one-id"}
        invalid = snapshot(story, plan)
        self.assertEqual(invalid["beats"][0]["character_contract_metadata_status"],
                         "invalid_planned_contract")

    def test_character_reference_artwork_requires_explicit_path_and_matching_hash(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "tomorrow-signal-mara-v1",
            "wardrobe_id": "mara-teal-jacket-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artwork = root / "approved" / "mara-reference.png"
            artwork.parent.mkdir()
            artwork.write_bytes(b"approved-reference-image-bytes")
            digest = hashlib.sha256(artwork.read_bytes()).hexdigest()
            manifest = {
                "tomorrow-signal-mara-v1": {
                    "path": "approved/mara-reference.png",
                    "sha256": digest,
                }
            }
            source = snapshot(story, character_reference_manifest=manifest,
                              reference_root=root)
            reference = source["beats"][0]["character_reference_artwork"]
            self.assertEqual(reference["status"], "verified_reference_artwork")
            self.assertEqual(reference["sha256"], digest)
            receipt, contact = evidence(source)
            contact["reference_artwork"] = {
                "status": "verified_reference_artwork",
                "character_bible_id": "tomorrow-signal-mara-v1",
                "sha256": digest,
            }
            packet = build_packet(source, receipt, contact)
            self.assertEqual(
                packet["beats"][0]["character_reference_artwork"]["status"],
                "verified_reference_artwork")
            self.assertFalse(packet["publication_approval"])

            artwork.write_bytes(b"changed-image")
            changed = snapshot(story, character_reference_manifest=manifest,
                               reference_root=root)
            self.assertEqual(
                changed["beats"][0]["character_reference_artwork"]["status"],
                "reference_artwork_hash_mismatch")

            traversal = snapshot(story, character_reference_manifest={
                "tomorrow-signal-mara-v1": {
                    "path": "../outside.png", "sha256": digest,
                }}, reference_root=root)
            self.assertEqual(
                traversal["beats"][0]["character_reference_artwork"]["status"],
                "invalid_reference_manifest")

        unconfigured = snapshot(story)
        self.assertEqual(
            unconfigured["beats"][0]["character_reference_artwork"]["status"],
            "not_configured")

    def test_duplicate_contact_sheet_reference_entries_are_rejected(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "mara-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artwork = root / "mara.png"
            artwork.write_bytes(b"approved-reference")
            digest = hashlib.sha256(artwork.read_bytes()).hexdigest()
            source = snapshot(story, character_reference_manifest={
                "mara-v1": {"path": "mara.png", "sha256": digest}
            }, reference_root=root)
            receipt, manifest = evidence(source)
            reference = {
                "status": "verified_reference_artwork",
                "character_bible_id": "mara-v1", "sha256": digest,
            }
            manifest["reference_artwork"] = [dict(reference), dict(reference)]
            with self.assertRaisesRegex(
                    ValueError, "duplicate_contact_sheet_character_reference_artwork"):
                build_packet(source, receipt, manifest)

    def test_contact_sheet_reference_hashes_and_ids_are_strictly_validated(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "mara-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artwork = root / "mara.png"
            artwork.write_bytes(b"approved-reference")
            digest = hashlib.sha256(artwork.read_bytes()).hexdigest()
            source = snapshot(story, character_reference_manifest={
                "mara-v1": {"path": "mara.png", "sha256": digest}
            }, reference_root=root)
            receipt, manifest = evidence(source)
            reference = {
                "status": "verified_reference_artwork",
                "character_bible_id": "mara-v1", "sha256": digest,
            }
            for invalid_hash in ("f" * 63, "g" * 64, ""):
                manifest["reference_artwork"] = dict(reference, sha256=invalid_hash)
                with self.assertRaisesRegex(
                        ValueError, "invalid_contact_sheet_character_reference_artwork"):
                    build_packet(source, receipt, manifest)
            manifest["reference_artwork"] = dict(reference, character_bible_id=" ")
            with self.assertRaisesRegex(
                    ValueError, "invalid_contact_sheet_character_reference_artwork"):
                build_packet(source, receipt, manifest)
            manifest["reference_artwork"] = [
                dict(reference), dict(reference, sha256="d" * 64)
            ]
            with self.assertRaisesRegex(
                    ValueError, "duplicate_contact_sheet_character_reference_artwork"):
                build_packet(source, receipt, manifest)

    def test_missing_character_reference_is_an_explicit_blocking_review_item(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "tomorrow-signal-mara-v1",
            "wardrobe_id": "mara-teal-jacket-v1",
        }
        source = snapshot(story)
        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        blocker = packet["beats"][0]["visual_inspection"]["character_reference_artwork"]
        self.assertTrue(blocker["review_required"])
        self.assertTrue(blocker["blocking"])
        self.assertEqual(blocker["status"], "missing_or_unverified")
        self.assertEqual(packet["review_blocker_count"], 2)
        self.assertIn(
            "character_reference_artwork_missing_or_unverified",
            [item["code"] for item in packet["review_blockers"]])
        self.assertFalse(packet["publication_approval"])

    def test_verified_character_reference_clears_only_artwork_blocker_not_human_review(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "tomorrow-signal-mara-v1",
            "wardrobe_id": "mara-teal-jacket-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artwork = root / "mara.png"
            artwork.write_bytes(b"approved-artwork")
            digest = hashlib.sha256(artwork.read_bytes()).hexdigest()
            source = snapshot(story, character_reference_manifest={
                "tomorrow-signal-mara-v1": {"path": "mara.png", "sha256": digest}
            }, reference_root=root)
            receipt, manifest = evidence(source)
            manifest["reference_artwork"] = {
                "status": "verified_reference_artwork",
                "character_bible_id": "tomorrow-signal-mara-v1",
                "sha256": digest,
            }
            packet = build_packet(source, receipt, manifest)
            review = packet["beats"][0]["visual_inspection"]["character_reference_artwork"]
            self.assertFalse(review["blocking"])
            self.assertEqual(review["status"], "reference_available_pending_human_comparison")
            self.assertEqual(packet["review_blocker_count"], 1)
            self.assertEqual(
                packet["review_blockers"][0]["code"],
                "wardrobe_reference_artwork_missing_or_unverified")
            self.assertEqual(
                packet["beats"][0]["visual_inspection"]["character_identity"]["status"],
                "pending")
            self.assertFalse(packet["publication_approval"])

    def test_missing_wardrobe_reference_is_an_explicit_blocking_review_item(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "mara-v1", "wardrobe_id": "mara-teal-v1",
        }
        source = snapshot(story)
        receipt, manifest = evidence(source)
        packet = build_packet(source, receipt, manifest)
        review = packet["beats"][0]["visual_inspection"]["wardrobe_reference_artwork"]
        self.assertTrue(review["review_required"])
        self.assertTrue(review["blocking"])
        self.assertEqual(review["status"], "missing_or_unverified")
        self.assertIn("wardrobe_reference_artwork_missing_or_unverified",
                      [item["code"] for item in packet["review_blockers"]])
        self.assertFalse(packet["publication_approval"])

    def test_verified_wardrobe_reference_is_hash_bound_but_still_requires_human_review(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "wardrobe_id": "mara-teal-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artwork = root / "wardrobe.png"
            artwork.write_bytes(b"approved-wardrobe")
            digest = hashlib.sha256(artwork.read_bytes()).hexdigest()
            source = snapshot(story, wardrobe_reference_manifest={
                "mara-teal-v1": {"path": "wardrobe.png", "sha256": digest}
            }, reference_root=root)
            receipt, manifest = evidence(source)
            manifest["wardrobe_reference_artwork"] = {
                "status": "verified_reference_artwork",
                "wardrobe_id": "mara-teal-v1", "sha256": digest,
            }
            packet = build_packet(source, receipt, manifest)
            review = packet["beats"][0]["visual_inspection"]["wardrobe_reference_artwork"]
            self.assertFalse(review["blocking"])
            self.assertEqual(review["status"], "reference_available_pending_human_comparison")
            self.assertFalse(packet["publication_approval"])
            manifest["wardrobe_reference_artwork"]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "contact_sheet_wardrobe_reference_mismatch"):
                build_packet(source, receipt, manifest)

    def test_multiple_character_and_wardrobe_references_are_bound_per_episode(self):
        story = original_story()
        story["story_beats"][0]["story_human_character"] = {
            "character_bible_id": "mara-v1", "wardrobe_id": "mara-teal-v1",
        }
        story["story_beats"][1]["story_human_character"] = {
            "character_bible_id": "eli-v1", "wardrobe_id": "eli-grey-v1",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifests = {}
            wardrobe_manifests = {}
            contact_characters = []
            contact_wardrobes = []
            for identity, filename in (("mara-v1", "mara.png"), ("eli-v1", "eli.png")):
                image = root / filename
                image.write_bytes((identity + "-approved").encode())
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                manifests[identity] = {"path": filename, "sha256": digest}
                contact_characters.append({
                    "status": "verified_reference_artwork",
                    "character_bible_id": identity, "sha256": digest,
                })
            for identity, filename in (("mara-teal-v1", "mara-wardrobe.png"),
                                       ("eli-grey-v1", "eli-wardrobe.png")):
                image = root / filename
                image.write_bytes((identity + "-approved").encode())
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                wardrobe_manifests[identity] = {"path": filename, "sha256": digest}
                contact_wardrobes.append({
                    "status": "verified_reference_artwork",
                    "wardrobe_id": identity, "sha256": digest,
                })
            source = snapshot(story, character_reference_manifest=manifests,
                              wardrobe_reference_manifest=wardrobe_manifests,
                              reference_root=root)
            receipt, contact = evidence(source)
            contact["reference_artwork"] = contact_characters
            contact["wardrobe_reference_artwork"] = contact_wardrobes
            packet = build_packet(source, receipt, contact)
            self.assertEqual(
                [beat["visual_inspection"]["character_reference_artwork"]["status"]
                 for beat in packet["beats"]],
                ["reference_available_pending_human_comparison"] * 2)
            self.assertEqual(
                [beat["visual_inspection"]["wardrobe_reference_artwork"]["status"]
                 for beat in packet["beats"]],
                ["reference_available_pending_human_comparison"] * 2)
            self.assertFalse(packet["publication_approval"])
            contact["reference_artwork"].pop()
            with self.assertRaisesRegex(ValueError, "contact_sheet_reference_artwork_mismatch"):
                build_packet(source, receipt, contact)

    def test_contact_sheet_places_verified_character_reference_beside_decoded_frames(self):
        from fractions import Fraction
        from PIL import Image
        class Frame:
            pts = 10
            def to_image(self):
                return Image.new("RGB", (120, 180), (40, 80, 120))
        class Stream:
            duration = 20
            time_base = Fraction(1, 1)
        class Container:
            streams = SimpleNamespace(video=[Stream()])
            duration = None
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def seek(self, *args, **kwargs):
                return None
            def decode(self, stream):
                return [Frame()]
        class AV:
            @staticmethod
            def open(*args, **kwargs):
                return Container()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "sample.mp4"
            video.write_bytes(b"synthetic video fixture")
            reference = root / "mara.png"
            Image.new("RGB", (160, 220), (10, 180, 120)).save(reference)
            digest = hashlib.sha256(reference.read_bytes()).hexdigest()
            output = root / "review.jpg"
            with patch.dict("sys.modules", {"av": AV}):
                from astra_v2.render_contact_sheet import create_contact_sheet
                result = create_contact_sheet(
                    video, output,
                    reference_artwork={
                        "path": "mara.png", "sha256": digest,
                        "character_bible_id": "tomorrow-signal-mara-v1",
                    }, reference_root=root)
            with Image.open(output) as sheet:
                self.assertEqual(sheet.size, (1080, 1280))
            self.assertEqual(result["reference_artwork"]["status"],
                             "verified_reference_artwork")
            manifest = json.loads(output.with_suffix(".json").read_text())
            self.assertEqual(manifest["reference_artwork"]["sha256"], digest)
            with self.assertRaisesRegex(ValueError, "reference_artwork_hash_mismatch"):
                with patch.dict("sys.modules", {"av": AV}):
                    create_contact_sheet(
                        video, root / "tampered.jpg",
                        reference_artwork={
                            "path": "mara.png", "sha256": "0" * 64,
                            "character_bible_id": "tomorrow-signal-mara-v1",
                        }, reference_root=root)

    def test_four_beats_align_to_actual_narration_timestamps_without_semantic_approval(self):
        story = original_story()
        story["story_beats"] += [
            {"speech": "The fox fits the key into the clock.",
             "visual_prompt": "A fox turns a brass key.", "visual": "clock",
             "story_beat": "mechanism"},
            {"speech": "The clock starts moving again.",
             "visual_prompt": "A fox smiles beside the working clock.",
             "visual": "clock", "story_beat": "payoff"},
        ]
        plan = [
            {"start": 0.0, "duration": 2.0, "story_subject": "fox"},
            {"start": 2.0, "duration": 3.0, "story_subject": "fox"},
            {"start": 5.0, "duration": 4.0, "story_subject": "fox"},
            {"start": 9.0, "duration": 1.0, "story_subject": "fox"},
        ]
        source = snapshot(story, plan)
        self.assertEqual(source["beat_midpoint_times_seconds"], [1.0, 3.5, 7.0, 9.5])
        receipt, manifest = evidence(source)
        receipt["shot_count"] = 4
        receipt["composited_shots"] = 4
        receipt["shots"] += [
            {"shot": 3, "status": "composited"},
            {"shot": 4, "status": "composited"},
        ]
        manifest["sample_strategy"] = "planned_beat_midpoints"
        manifest["sample_times_seconds"] = [1.0, 3.5, 7.0, 9.5]
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["sample_alignment"], "planned_storybeat_midpoints")
        self.assertEqual([beat["contact_sheet_frame_index"] for beat in packet["beats"]],
                         [1, 2, 3, 4])
        scene_rows = [beat["scene_visual_evidence"] for beat in packet["beats"]]
        self.assertEqual([row["story_beat_index"] for row in scene_rows], [1, 2, 3, 4])
        self.assertEqual([row["shot_index"] for row in scene_rows], [1, 2, 3, 4])
        self.assertEqual([row["decoded_frame"]["timestamp_seconds"] for row in scene_rows],
                         [1.0, 3.5, 7.0, 9.5])
        self.assertTrue(all(row["decoded_frame"]["alignment"] == "timestamp_verified"
                            for row in scene_rows))
        self.assertTrue(all(row["human_visual_verdict"] == "pending"
                            for row in scene_rows))
        self.assertEqual(packet["semantic_quality"], "not_verified")
        self.assertFalse(packet["publication_approval"])
        self.assertTrue(all(b["narrated_action_visible"] == "not_verified"
                            for b in packet["beats"]))
        for bad in ([1.0, 3.5, 8.0, 9.5], [1.0, 3.5, 7.0, 9.51]):
            with self.subTest(bad=bad), self.assertRaisesRegex(
                    ValueError, "storybeat_frame_timestamps_mismatch"):
                build_packet(source, receipt, {**manifest, "sample_times_seconds": bad})

    def test_shot_midpoints_reject_boolean_and_string_timestamps(self):
        story = original_story()
        valid = [{"start": 0, "duration": 1}, {"start": 1, "duration": 1}]
        self.assertEqual(snapshot(story, valid)["beat_midpoint_times_seconds"],
                         [0.5, 1.5])
        invalid_plans = [
            [{"start": True, "duration": 1}, valid[1]],
            [{"start": "0", "duration": 1}, valid[1]],
            [ {"start": 0, "duration": False}, valid[1]],
            [{"start": 0, "duration": "1"}, valid[1]],
        ]
        for plan in invalid_plans:
            with self.subTest(plan=plan):
                self.assertIsNone(
                    snapshot(story, plan)["beat_midpoint_times_seconds"])

    def test_contact_sheet_timestamps_must_be_bounded_and_strictly_increasing(self):
        story = original_story()
        story["story_beats"] += [
            {"speech": "The key turns."},
            {"speech": "The clock chimes."},
        ]
        plan = [{"start": i, "duration": 1} for i in range(4)]
        source = snapshot(story, plan)
        receipt, manifest = evidence(source)
        receipt["shot_count"] = 4
        receipt["shots"] = [
            {"shot": i, "status": "composited"} for i in range(1, 5)
        ]
        valid_times = list(source["beat_midpoint_times_seconds"])
        manifest.update({
            "sample_strategy": "planned_beat_midpoints",
            "sample_count": 4,
            "sample_times_seconds": valid_times,
        })
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["sample_alignment"], "planned_storybeat_midpoints")

        for invalid_times in (
                [-0.0005, 1.5, 2.5, 3.5],
                [0.5, 1.5, 1.5, 3.5],
                [0.5, 2.5, 1.5, 3.5],
                [0.5, 1.5, 2.5, 3600.001]):
            candidate = {**source, "beat_midpoint_times_seconds": invalid_times}
            with self.subTest(invalid_times=invalid_times), self.assertRaisesRegex(
                    ValueError, "storybeat_frame_timestamps_mismatch"):
                build_packet(candidate, receipt, manifest)

        out_of_range_samples = {
            **manifest, "sample_times_seconds": [0.5, 1.5, 2.5, 3600.001],
        }
        with self.assertRaisesRegex(ValueError, "invalid_decoded_frame_samples"):
            build_packet(source, receipt, out_of_range_samples)

    def test_missing_or_ambiguous_plan_does_not_invent_midpoint_alignment(self):
        story = original_story()
        story["story_beats"] += [
            {"speech": "And the key turns."},
            {"speech": "The clock chimes."},
        ]
        plans = [
            [],
            [{"start": 0, "duration": 1}] * 4,
            [{"start": 0, "duration": 1}, {"start": 1, "duration": 1},
             {"start": 2, "duration": float("nan")},
             {"start": 3, "duration": 1}],
        ]
        for plan in plans:
            with self.subTest(plan=plan):
                source = snapshot(story, plan)
                self.assertIsNone(source["beat_midpoint_times_seconds"])
                receipt, manifest = evidence(source)
                receipt["shot_count"] = 4
                receipt["shots"] *= 2
                self.assertEqual(build_packet(source, receipt, manifest)["sample_alignment"],
                                 "not_established")
                with self.assertRaisesRegex(ValueError, "storybeat_frame_timestamps_mismatch"):
                    build_packet(source, receipt, {
                        **manifest,
                        "sample_strategy": "planned_beat_midpoints"})

    def test_hash_and_identity_mismatches_fail_closed(self):
        source = snapshot(original_story())
        receipt, manifest = evidence(source)
        for change in ("video_hash", "sheet_hash", "story_id", "no_shots", "missing_samples"):
            with self.subTest(change=change):
                r, m = dict(receipt), dict(manifest)
                if change == "video_hash":
                    m["source_mp4_sha256"] = "b" * 64
                elif change == "sheet_hash":
                    m["contact_sheet_sha256"] = "wrong"
                elif change == "story_id":
                    r["content_id"] = "wrong-story"
                elif change == "no_shots":
                    r["shots"] = []
                else:
                    m["sample_times_seconds"] = []
                with self.assertRaises(ValueError):
                    build_packet(source, r, m)

    def test_garbled_sample_times_do_not_verify(self):
        source = snapshot(original_story())
        receipt, manifest = evidence(source)
        for invalid in ([0.3, 0.2, 1, 2], [0.1, 0.1, 1, 2],
                        [0, float("nan"), 1, 2], [True, 0.2, 1, 2]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                build_packet(source, receipt, {**manifest, "sample_times_seconds": invalid})

    def test_missing_or_foreign_storyboard_does_not_claim_approval(self):
        self.assertIsNone(snapshot({"genre": "current"}))
        self.assertEqual(snapshot({"genre": "fiction", "story_beats": []})["status"],
                         "invalid_storyboard")
        source = snapshot(original_story())
        self.assertEqual(source["status"], "captured")
        with self.assertRaises(ValueError):
            build_packet({"status": "invalid_storyboard"}, *evidence(source))

    def test_mismatched_plan_does_not_invent_asset_to_storybeat_alignment(self):
        source = snapshot(original_story(), plan=[{"story_action": "pick"}])
        receipt, manifest = evidence(source)
        receipt["shot_count"] = 1
        receipt["shots"] = receipt["shots"][:1]
        packet = build_packet(source, receipt, manifest)
        self.assertTrue(all(x["asset_shot_status"] == "not_aligned"
                            for x in packet["beats"]))
        self.assertFalse(packet["publication_approval"])

    def test_writer_serializes_bounded_evidence_only(self):
        source = snapshot(original_story())
        receipt, manifest = evidence(source)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "review.story-review.json"
            jpeg = Path(folder) / "review.jpg"
            jpeg.write_bytes(b"sampled frames fixture")
            manifest["contact_sheet_sha256"] = hashlib.sha256(jpeg.read_bytes()).hexdigest()
            result = write_packet(source, receipt, manifest, output,
                                  contact_sheet_path=jpeg)
            packet = json.loads(output.read_text())
            self.assertEqual(result["source_mp4_sha256"], receipt["video_sha256"])
            self.assertFalse(result["publication_approval"])
            self.assertFalse(packet["publication_approval"])
            self.assertLess(output.stat().st_size, 30_000)

    def test_compositor_finish_emits_bound_packet_without_approving(self):
        from astra_v2.asset_usage_audit import begin, observe, finish
        story = original_story()
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            video = directory / "actual.mp4"
            video.write_bytes(b"test synthetic video hash only, no encoded frames")
            digest = hashlib.sha256(video.read_bytes()).hexdigest()
            review_dir = directory / "review"
            sheet = review_dir / "sample.jpg"
            manifest_path = sheet.with_suffix(".json")

            def sampled(*args, **kwargs):
                review_dir.mkdir(exist_ok=True)
                sheet.write_bytes(b"mock sheet; separately decoded frame tests exist")
                contact_hash = hashlib.sha256(sheet.read_bytes()).hexdigest()
                manifest_path.write_text(json.dumps({
                    "source_mp4_sha256": digest,
                    "contact_sheet_sha256": contact_hash,
                    "sample_count": 4,
                    "sample_times_seconds": [0.2, 0.6, 1.0, 1.4],
                    "semantic_quality": "not_verified", "publication_approval": False,
                }))
                return {"path": str(sheet), "manifest": str(manifest_path),
                        "source_mp4_sha256": digest, "sample_count": 4}
            env = {"ASTRA_ASSET_PACK_ENABLED": "1", "ASTRA_ASSET_PACK_AUDIT": "1",
                   "ASTRA_ASSET_AUDIT_DIR": str(directory / "asset-audit"),
                   "ASTRA_VISUAL_REVIEW_SHEET": "1",
                   "ASTRA_VISUAL_REVIEW_DIR": str(review_dir)}
            with patch.dict(os.environ, env), patch.dict("sys.modules", {"astra_v2.render_contact_sheet": SimpleNamespace(create_contact_sheet=sampled)}):
                self.assertTrue(begin(story, 2, plan=[
                    {"story_subject": "fox", "story_action": "look"},
                    {"story_subject": "fox", "story_action": "pick"},
                ]))
                for i in (1, 2):
                    observe(i, {"scene": None, "source_field": None,
                                "matched_term": None}, "scene_unresolved", story["content_id"])
                receipt = finish(video, renderer="studio-test", expected_shots=2)
            review = list(review_dir.glob("*.story-review.json"))
            self.assertEqual(len(review), 1)
            packet = json.loads(review[0].read_text())
            self.assertEqual(packet["source_mp4_sha256"], receipt["video_sha256"])
            self.assertEqual(packet["story_sha256"], snapshot(story)["story_sha256"])
            self.assertFalse(packet["publication_approval"])
            self.assertEqual(packet["semantic_quality"], "not_verified")

    def test_actual_asset_audit_forwards_narration_midpoints_to_decoder(self):
        from astra_v2.asset_usage_audit import begin, observe, finish
        story = original_story()
        story["story_beats"] += [
            {"speech": "A fox places the key.", "visual": "clock"},
            {"speech": "The clock works.", "visual": "clock"},
        ]
        plan = [
            {"start": 0, "duration": 2, "story_action": "look"},
            {"start": 2, "duration": 2, "story_action": "pick"},
            {"start": 4, "duration": 2, "story_action": "hold"},
            {"start": 6, "duration": 2, "story_action": "look"},
        ]
        expected = [1.0, 3.0, 5.0, 7.0]
        captured = []
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            video = folder / "actual.mp4"
            video.write_bytes(b"synthetic SHA256 receipt fixture")
            digest = hashlib.sha256(video.read_bytes()).hexdigest()
            review_dir = folder / "review"
            def sampled(_, output, **kwargs):
                captured.append(kwargs.get("sample_times_seconds"))
                img = Path(output)
                img.parent.mkdir(parents=True, exist_ok=True)
                img.write_bytes(b"fake decoded sheet; unit integration only")
                sample_manifest = {
                    "source_mp4_sha256": digest,
                    "contact_sheet_sha256": hashlib.sha256(img.read_bytes()).hexdigest(),
                    "sample_count": 4,
                    "sample_times_seconds": expected,
                    "sample_strategy": "planned_beat_midpoints",
                }
                manifest = img.with_suffix(".json")
                manifest.write_text(json.dumps(sample_manifest))
                return {"path": str(img), "manifest": str(manifest),
                        "source_mp4_sha256": digest, "sample_count": 4}
            with patch.dict(os.environ, {
                "ASTRA_ASSET_PACK_ENABLED": "1", "ASTRA_ASSET_PACK_AUDIT": "1",
                "ASTRA_ASSET_AUDIT_DIR": str(folder / "receipts"),
                "ASTRA_VISUAL_REVIEW_SHEET": "1",
                "ASTRA_VISUAL_REVIEW_DIR": str(review_dir),
            }), patch.dict("sys.modules", {"astra_v2.render_contact_sheet": SimpleNamespace(create_contact_sheet=sampled)}):
                self.assertTrue(begin(story, 4, plan=plan))
                for i in range(1, 5):
                    observe(i, {"scene": None, "source_field": None,
                                "matched_term": None}, "scene_unresolved",
                            story["content_id"])
                receipt = finish(video, renderer="studio-test", expected_shots=4)
            self.assertEqual(captured, [expected])
            packets = list(review_dir.glob("*.story-review.json"))
            self.assertEqual(len(packets), 1)
            packet = json.loads(packets[0].read_text())
            self.assertEqual(packet["sample_alignment"], "planned_storybeat_midpoints")
            self.assertEqual(packet["source_mp4_sha256"], receipt["video_sha256"])
            self.assertFalse(packet["publication_approval"])
            self.assertEqual(packet["semantic_quality"], "not_verified")

    def test_receipt_shot_order_cannot_swap_scene_evidence(self):
        source = snapshot(original_story(), [
            {"start": 0.0, "duration": 0.4},
            {"start": 0.4, "duration": 0.4},
        ])
        receipt, manifest = evidence(source)
        receipt["shots"] = [
            {"shot": 2, "status": "second-shot"},
            {"shot": 1, "status": "first-shot"},
        ]
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["beats"][0]["asset_shot_status"], "first-shot")
        self.assertEqual(packet["beats"][1]["asset_shot_status"], "second-shot")

        receipt["shots"][1]["shot"] = 2
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["beats"][0]["asset_shot_status"], "not_aligned")
        self.assertEqual(packet["sample_alignment"], "not_established")
        self.assertFalse(packet["publication_approval"])

    def test_malformed_storyboard_beat_identity_fails_closed(self):
        source = snapshot(original_story())
        receipt, manifest = evidence(source)
        malformed = []
        duplicate = {**source, "beats": [dict(x) for x in source["beats"]]}
        duplicate["beats"][1]["beat"] = 1
        malformed.append(duplicate)
        out_of_order = {**source, "beats": [dict(x) for x in source["beats"]]}
        out_of_order["beats"][0]["beat"] = 2
        out_of_order["beats"][1]["beat"] = 1
        malformed.append(out_of_order)
        boolean_index = {**source, "beats": [dict(x) for x in source["beats"]]}
        boolean_index["beats"][0]["beat"] = True
        malformed.append(boolean_index)
        invalid_plan_count = {**source, "planned_shots": -1}
        malformed.append(invalid_plan_count)
        for candidate in malformed:
            with self.subTest(candidate=candidate), self.assertRaisesRegex(
                    ValueError, "invalid_storyboard_beat_identity"):
                build_packet(candidate, receipt, manifest)

    def test_missing_malformed_and_out_of_range_shot_numbers_fail_closed(self):
        source = snapshot(original_story(), [
            {"start": 0.0, "duration": 0.4},
            {"start": 0.4, "duration": 0.4},
        ])
        receipt, manifest = evidence(source)
        invalid_receipts = [
            [{"status": "missing-shot-id"}, {"shot": 2, "status": "valid"}],
            [{"shot": 1.0, "status": "float-is-not-an-id"},
             {"shot": 2, "status": "valid"}],
            [{"shot": True, "status": "bool-is-not-an-id"},
             {"shot": 2, "status": "valid"}],
            [{"shot": 0, "status": "below-range"},
             {"shot": 2, "status": "valid"}],
            [{"shot": 1, "status": "valid"},
             {"shot": 3, "status": "above-range"}],
        ]
        for shots in invalid_receipts:
            with self.subTest(shots=shots):
                packet = build_packet(source, {**receipt, "shots": shots}, manifest)
                self.assertTrue(all(
                    beat["asset_shot_status"] == "not_aligned"
                    for beat in packet["beats"]))
                self.assertTrue(all(
                    beat["scene_visual_evidence"]["decoded_frame"]["alignment"]
                    == "not_established" for beat in packet["beats"]))
                self.assertEqual(packet["sample_alignment"], "not_established")
                self.assertFalse(packet["publication_approval"])

    def test_swapped_contact_jpeg_cannot_generate_review_packet(self):
        source = snapshot(original_story())
        receipt, manifest = evidence(source)
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "sheet.jpg"
            output = Path(folder) / "review.story-review.json"
            image.write_bytes(b"original frame samples")
            manifest["contact_sheet_sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
            image.write_bytes(b"tampered frame samples")
            with self.assertRaisesRegex(ValueError, "contact_sheet_hash_mismatch"):
                write_packet(source, receipt, manifest, output,
                             contact_sheet_path=image)
            self.assertFalse(output.exists())

    def test_preload_and_publisher_archive_visual_evidence(self):
        root = Path(__file__).resolve().parents[1]
        pre = (root / ".github/workflows/astra-v2-preload.yml").read_text()
        publisher = (root / ".github/workflows/astra-v2-publish.yml").read_text()
        self.assertIn("ASTRA_VISUAL_REVIEW_SHEET: '1'", pre)
        self.assertIn("astra-preload-story-review-", pre)
        self.assertIn("ASTRA_VISUAL_REVIEW_SHEET: '1'", publisher)
        self.assertIn("Archive sampled MP4 frames for manual visual review", publisher)
        renderer = (root / "studio_renderer.py").read_text()
        self.assertIn("begin_asset_audit(ch, len(plan), plan=plan)", renderer)


    def test_seven_scene_frames_align_to_all_seven_authored_beats(self):
        story = original_story()
        story["story_beats"] = [
            {"speech": f"Beat {i} advances the story.",
             "visual_prompt": f"A fox performs the action for beat {i}."}
            for i in range(1, 8)
        ]
        plan = [{"start": float(i), "duration": 1.0} for i in range(7)]
        source = snapshot(story, plan)
        digest = "a" * 64
        receipt = {
            "content_id": story["content_id"],
            "video_sha256": digest,
            "shot_count": 7,
            "composited_shots": 7,
            "asset_coverage_status": "full",
            "shots": [{"shot": i, "status": "composited", "pixel_changed": True}
                      for i in range(1, 8)],
        }
        times = [0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5]
        manifest = {
            "source_mp4_sha256": digest,
            "contact_sheet_sha256": "b" * 64,
            "sample_count": 7,
            "sample_times_seconds": times,
            "sample_strategy": "planned_beat_midpoints",
            "reference_artwork": {"status": "not_configured"},
            "wardrobe_reference_artwork": {"status": "not_configured"},
            "semantic_quality": "not_verified",
            "publication_approval": False,
        }
        packet = build_packet(source, receipt, manifest)
        self.assertEqual(packet["sample_alignment"], "planned_storybeat_midpoints")
        self.assertEqual(packet["frame_sample_count"], 7)
        self.assertEqual(
            [row["contact_sheet_frame_index"] for row in packet["beats"]],
            list(range(1, 8)))
        self.assertEqual(
            [row["scene_visual_evidence"]["decoded_frame"]["alignment"]
             for row in packet["beats"]],
            ["timestamp_verified"] * 7)
        self.assertEqual(packet["semantic_quality"], "not_verified")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])


class NarrationSceneConflictTests(unittest.TestCase):
    def test_workshop_narration_with_space_compositor_scene_is_high_priority(self):
        from astra_v2.scene_visual_relevance_review import build_scene_visual_relevance_review
        beat = {"speech": "Imagine a forgotten inventor's workshop."}
        shot = {"scene": "space", "asset": {"id": "orbital-art", "path": "art/orbit.png", "sha256": "a" * 64}}
        review = build_scene_visual_relevance_review(beat, shot)
        self.assertEqual(review["priority"], "high")
        self.assertIn("narration_scene_compositor_scene_mismatch", review["reason_codes"])
        self.assertEqual(review["comparison_context"]["narration_scene_hint"], "workshop")
        self.assertEqual(review["human_verdict"], "pending")
        self.assertFalse(review["automated_semantic_verdict"])
        self.assertFalse(review["publication_approval"])

    def test_matching_narration_and_compositor_scene_does_not_add_conflict_flag(self):
        from astra_v2.scene_visual_relevance_review import build_scene_visual_relevance_review
        beat = {"speech": "Imagine a forgotten inventor's workshop."}
        shot = {"scene": "workshop", "asset": {"id": "workshop-art", "path": "art/workshop.png", "sha256": "b" * 64}}
        review = build_scene_visual_relevance_review(beat, shot)
        self.assertNotIn("narration_scene_compositor_scene_mismatch", review["reason_codes"])
        self.assertEqual(review["human_verdict"], "pending")


if __name__ == "__main__":
    unittest.main()


class DecodedFrameEvidenceTests(unittest.TestCase):
    def test_timestamp_aligned_beats_receive_individual_hash_pinned_frame_refs(self):
        story = original_story()
        plan = [
            {"start": 0.0, "duration": 0.4, "story_subject": "fox"},
            {"start": 0.4, "duration": 0.4, "story_subject": "fox"},
        ]
        source = snapshot(story, plan)
        receipt, manifest = evidence(source)
        manifest.update({
            "sample_count": 2,
            "sample_times_seconds": [0.2, 0.6],
            "sample_strategy": "planned_beat_midpoints",
            "decoded_frames": [
                {"frame_index": 1, "timestamp_seconds": 0.2,
                 "filename": "review-frame-01.png", "sha256": "c" * 64,
                 "width": 1080, "height": 1920},
                {"frame_index": 2, "timestamp_seconds": 0.6,
                 "filename": "review-frame-02.png", "sha256": "d" * 64,
                 "width": 1080, "height": 1920},
            ],
        })
        packet = build_packet(source, receipt, manifest)
        first = packet["beats"][0]["scene_visual_evidence"]["decoded_frame"]
        second = packet["beats"][1]["scene_visual_evidence"]["decoded_frame"]
        self.assertEqual(first["alignment"], "timestamp_verified")
        self.assertEqual(first["decoded_image"]["filename"], "review-frame-01.png")
        self.assertEqual(first["decoded_image"]["sha256"], "c" * 64)
        self.assertEqual(second["decoded_image"]["filename"], "review-frame-02.png")
        self.assertNotEqual(first["decoded_image"]["filename"], second["decoded_image"]["filename"])
        self.assertEqual(packet["review_status"], "pending_independent_visual_inspection")
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["publication_triggered"])

    def test_decoded_frame_timestamp_mismatch_is_rejected(self):
        story = original_story()
        plan = [
            {"start": 0.0, "duration": 0.4, "story_subject": "fox",
             "story_action": "inspect", "visual": "A fox inspects a clock."},
            {"start": 0.4, "duration": 0.4, "story_subject": "fox",
             "story_action": "reach", "visual": "A fox reaches for a key."},
        ]
        source = snapshot(story, plan)
        receipt, manifest = evidence(source)
        receipt["shots"][0].update({
            "scene": "workshop", "status": "composited", "pixel_changed": True,
            "asset": {"id": "workshop-bg-01", "path": "art/workshop.png",
                      "sha256": "c" * 64, "license": "CC0", "source": "verified-pack"},
        })
        manifest.update({
            "sample_count": 2,
            "sample_times_seconds": [0.2, 0.6],
            "sample_strategy": "planned_beat_midpoints",
            "decoded_frames": [
                {"frame_index": 1, "timestamp_seconds": 0.2,
                 "filename": "frame-01.png", "sha256": "c" * 64},
                {"frame_index": 2, "timestamp_seconds": 0.9,
                 "filename": "frame-02.png", "sha256": "d" * 64},
            ],
        })
        with self.assertRaisesRegex(ValueError, "invalid_decoded_frame_evidence"):
            build_packet(source, receipt, manifest)


class OfflineReviewHtmlTests(unittest.TestCase):
    def test_packet_writes_escaped_per_beat_html_with_verified_frame_links(self):
        story = original_story()
        story["story_beats"][0]["speech"] = '<script>alert("x")</script> The fox sees the clock.'
        plan = [
            {"start": 0.0, "duration": 0.4},
            {"start": 0.4, "duration": 0.4},
        ]
        source = snapshot(story, plan)
        receipt, manifest = evidence(source)
        receipt["shots"][0].update({
            "scene": "workshop", "status": "composited", "pixel_changed": True,
            "asset": {"id": "workshop-bg-01", "path": "art/workshop.png",
                      "sha256": "c" * 64, "license": "CC0", "source": "verified-pack"},
        })
        frame_names = ["review-frame-01.png", "review-frame-02.png"]
        decoded = []
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sheet = root / "review.jpg"
            sheet.write_bytes(b"contact sheet fixture")
            for index, name in enumerate(frame_names, 1):
                frame = root / name
                frame.write_bytes(f"frame-{index}".encode())
                decoded.append({
                    "frame_index": index,
                    "timestamp_seconds": [0.2, 0.6][index - 1],
                    "filename": name,
                    "sha256": hashlib.sha256(frame.read_bytes()).hexdigest(),
                    "width": 1080,
                    "height": 1920,
                })
            manifest.update({
                "sample_count": 2,
                "sample_times_seconds": [0.2, 0.6],
                "sample_strategy": "planned_beat_midpoints",
                "decoded_frames": decoded,
            })
            manifest["contact_sheet_sha256"] = hashlib.sha256(sheet.read_bytes()).hexdigest()
            sheet.with_suffix(".json").write_text(json.dumps(manifest), encoding="utf-8")
            output = root / "packet.json"
            result = write_packet(source, receipt, manifest, output,
                                  contact_sheet_path=sheet)
            html = Path(result["html_review_path"]).read_text(encoding="utf-8")
            self.assertIn('src="review-frame-01.png"', html)
            self.assertIn('src="review-frame-02.png"', html)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("<script>alert", html)
            self.assertIn("Publication approval: false", html)
            self.assertIn("Planned action", html)
            self.assertIn("inspect", html)
            self.assertIn("workshop-bg-01", html)
            self.assertIn("c" * 64, html)
            self.assertIn("pixel changed: True", html)
            self.assertEqual(json.loads(output.read_text())["publication_approval"], False)
