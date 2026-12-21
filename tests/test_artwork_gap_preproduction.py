"""Tests for the dry-run-first artwork gap preproduction bridge."""
import io
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from PIL import Image

from astra_v2.artwork_gap_preproduction import preproduce_gap_packet


def packet():
    return {
        "schema_version": 1,
        "kind": "astra_independent_scene_artwork_review_packet",
        "semantic_quality": "not_verified",
        "automatic_image_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
        "tasks": [{
            "content_id": "story-1",
            "scene_id": "custom-scene-a",
            "illustration_request": {
                "status": "prepared_not_submitted",
                "story_content_id": "story-1",
                "review_scene_id": "custom-scene-a",
                "source_scene_ordinal": "002",
                "story_visual_sha256": "a" * 64,
                "prompt": "A fox turns a brass key in a clock room.",
                "continuity_status": "not_verified",
                "provider_submitted": False,
                "asset_generated": False,
            },
        }],
    }


def image_bytes():
    image = Image.new("RGB", (512, 768))
    pixels = image.load()
    for y in range(image.height):
        for x in range(image.width):
            pixels[x, y] = ((x * 17) % 256, (y * 11) % 256,
                            ((x + y) * 7) % 256)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


class ArtworkGapPreproductionTests(unittest.TestCase):
    def test_default_dry_run_never_calls_provider_or_creates_asset(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            result = preproduce_gap_packet(
                packet(), folder, generator=lambda prompt: calls.append(prompt), execute=False
            )
            self.assertEqual(result["mode"], "dry_run")
            self.assertEqual(result["provider_calls"], 0)
            self.assertEqual(calls, [])
            self.assertEqual(result["assets"][0]["status"], "prepared_not_submitted")
            self.assertFalse(result["publication_approval"])
            self.assertFalse(result["assets"][0]["approved"])
            self.assertFalse((Path(folder) / "sha256").exists())

    def test_execute_stores_review_only_asset_and_never_approves_it(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            result = preproduce_gap_packet(
                packet(), folder, generator=lambda prompt: calls.append(prompt) or image_bytes(),
                execute=True,
            )
            row = result["assets"][0]
            self.assertEqual(len(calls), 1)
            self.assertEqual(result["provider_calls"], 1)
            self.assertEqual(row["status"], "review_only")
            self.assertEqual(row["story_content_id"], "story-1")
            self.assertEqual(row["content_id"], row["story_content_id"])
            self.assertIn("request_sha256", row)
            self.assertTrue(row["provider_submitted"])
            self.assertTrue(row["asset_generated"])
            self.assertEqual(row["continuity_status"], "not_verified")
            self.assertFalse(row["approved"])
            self.assertFalse(row["production_ready"])
            self.assertFalse(result["publication_approval"])
            self.assertTrue(Path(folder, row["path"]).is_file())

    def test_cached_asset_is_reused_without_second_provider_call(self):
        calls = []
        with tempfile.TemporaryDirectory() as folder:
            generate = lambda prompt: calls.append(prompt) or image_bytes()
            first = preproduce_gap_packet(packet(), folder, generator=generate, execute=True)
            second = preproduce_gap_packet(packet(), folder, generator=generate, execute=True)
            self.assertEqual(first["assets"][0]["status"], "review_only")
            self.assertEqual(second["assets"][0]["status"], "cached_review_only")
            self.assertEqual(second["assets"][0]["story_content_id"], "story-1")
            self.assertIn("request_sha256", second["assets"][0])
            self.assertEqual(len(calls), 1)
            self.assertEqual(second["provider_calls"], 0)
            self.assertFalse(second["assets"][0]["approved"])

    def test_mismatched_scene_identity_fails_closed(self):
        value = packet()
        value["tasks"][0]["illustration_request"]["review_scene_id"] = "other-scene"
        with tempfile.TemporaryDirectory() as folder:
            result = preproduce_gap_packet(value, folder, execute=True,
                                            generator=lambda prompt: self.fail("must not call"))
            self.assertEqual(result["assets"][0]["status"], "not_prepared")
            self.assertEqual(result["assets"][0]["reason"], "invalid_scene_prompt_binding")
            self.assertEqual(result["provider_calls"], 0)

    def test_unprepared_task_is_not_sent_to_provider(self):
        value = packet()
        value["tasks"][0]["illustration_request"] = {
            "status": "not_prepared", "reason": "source_beat_unverified"
        }
        with tempfile.TemporaryDirectory() as folder:
            result = preproduce_gap_packet(value, folder, execute=True,
                                            generator=lambda prompt: self.fail("must not call"))
            self.assertEqual(result["assets"][0]["reason"], "source_beat_unverified")
            self.assertEqual(result["provider_calls"], 0)


    def test_failover_provider_attempts_share_one_global_request_budget(self):
        value = packet()
        second = dict(value["tasks"][0])
        second["scene_id"] = "custom-scene-b"
        second["illustration_request"] = dict(second["illustration_request"])
        second["illustration_request"]["review_scene_id"] = "custom-scene-b"
        second["illustration_request"]["source_scene_ordinal"] = "003"
        second["illustration_request"]["prompt"] = "A fox opens a wooden door."
        value["tasks"].append(second)
        attempts = []

        def generate(prompt, *, max_attempts=None, attempt_counter=None):
            self.assertEqual(max_attempts, 1)
            attempts.append(prompt)
            attempt_counter.append(1)
            return image_bytes()

        with tempfile.TemporaryDirectory() as folder, \
             patch("astra_v2.artwork_gap_preproduction.configured_free_image_providers",
                   return_value=[(("https://free.example/image", "model-a"), "")]), \
             patch("astra_v2.artwork_gap_preproduction.generate_free_image_with_failover",
                   side_effect=generate):
            result = preproduce_gap_packet(value, folder, limit=1, execute=True)

        self.assertEqual(len(attempts), 1)
        self.assertEqual(result["provider_calls"], 1)
        self.assertEqual(result["assets"][0]["status"], "review_only")
        self.assertEqual(result["assets"][1]["status"], "pending_budget")
        self.assertFalse(result["assets"][1]["provider_submitted"])

    def test_rejects_publication_enabled_packet(self):
        value = packet()
        value["publication_approval"] = True
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "untrusted_artwork_review_packet"):
                preproduce_gap_packet(value, folder)


if __name__ == "__main__":
    unittest.main()
