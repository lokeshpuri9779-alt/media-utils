"""Character-consistency seed/reference plumbing (opt-in, default unchanged)."""
import base64
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from astra_v2.artwork_gap_preproduction import preproduce_gap_packet
from astra_v2.character_consistency import (
    MAX_SEED, conditioning_record, derive_character_seed, identity_from_story)
from astra_v2.omniroute_image_assets import (
    generate_image, preproduce, provider_conditioning_support, store_asset)
from astra_v2.story_art_direction import illustration_requests

MARA = {"character_id": "tomorrow-signal-mara",
        "character_bible_id": "tomorrow-signal-mara-v1",
        "character_name": "Mara", "wardrobe_id": "mara-teal-jacket-v1"}


def png_bytes(width=512, height=768):
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            pixels[x, y] = ((x * 17) % 256, (y * 11) % 256, ((x + y) * 7) % 256)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def story(**extra):
    base = {"content_id": "story-1", "title": "Signal",
            "visual_bible": {"style": "storybook",
                             "characters": {"Mara": "teal jacket, dark bob"}},
            "story_beats": [
                {"speech": "Mara opens the door.", "visual_prompt": "Mara opens a door"},
                {"speech": "Mara climbs.", "visual_prompt": "Mara climbs stairs"}]}
    base.update(extra)
    return base


def queue(**story_extra):
    return {"rewrites": [{"status": "awaiting_independent_editorial_approval",
                          "story": story(**story_extra)}]}


class SeedDerivationTests(unittest.TestCase):
    def test_deterministic_and_normalization_stable(self):
        seed = derive_character_seed(MARA)
        self.assertEqual(seed, derive_character_seed(dict(reversed(list(MARA.items())))))
        self.assertEqual(seed, derive_character_seed(
            {**MARA, "character_name": "  MARA ", "blank": "  "}))
        self.assertTrue(0 <= seed <= MAX_SEED)

    def test_distinct_characters_distinct_seeds(self):
        self.assertNotEqual(derive_character_seed(MARA), derive_character_seed(
            {**MARA, "character_id": "other", "character_name": "Ivo"}))
        self.assertNotEqual(derive_character_seed(MARA), derive_character_seed(
            {**MARA, "wardrobe_id": "mara-red-coat-v1"}))

    def test_invalid_identity_rejected(self):
        for bad in ({}, {"character_name": " "}, {"x": True}, "Mara", None):
            with self.assertRaises(ValueError):
                derive_character_seed(bad)

    def test_identity_gating_default_off(self):
        self.assertIsNone(identity_from_story(story()))
        self.assertIsNotNone(identity_from_story(story(character_id="mara")))
        self.assertIsNotNone(identity_from_story(
            story(character_consistency_seed=True)))
        self.assertIsNone(identity_from_story(
            {"character_consistency_seed": True}))


class ArtDirectionTests(unittest.TestCase):
    def test_default_requests_have_no_seed_and_same_prompt(self):
        default = illustration_requests(story())
        seeded = illustration_requests(story(**MARA))
        self.assertTrue(all("character_seed" not in r for r in default))
        self.assertEqual([r["prompt"] for r in default],
                         [r["prompt"] for r in seeded])

    def test_same_seed_every_scene(self):
        requests = illustration_requests(story(**MARA))
        seeds = {r["character_seed"] for r in requests}
        self.assertEqual(len(seeds), 1)
        self.assertEqual(seeds.pop(), derive_character_seed(
            identity_from_story(story(**MARA))))
        self.assertTrue(all(len(r["character_identity_sha256"]) == 64
                            for r in requests))


class GenerateImageConditioningTests(unittest.TestCase):
    def capture(self, config, response, **kwargs):
        seen = {}

        def requester(request):
            seen["payload"] = request.data
            return response

        result = generate_image("a prompt", requester=requester,
                                config=config, api_key="k", **kwargs)
        return result, seen["payload"]

    def test_default_payloads_byte_identical_to_before(self):
        _, payload = self.capture(
            ("https://api.cloudflare.com/client/v4/accounts/a/ai/run/"
             "@cf/black-forest-labs/flux-1-schnell",
             "@cf/black-forest-labs/flux-1-schnell"),
            json.dumps({"success": True, "result": {
                "image": base64.b64encode(png_bytes()).decode()}}).encode())
        self.assertEqual(payload, json.dumps(
            {"prompt": "a prompt", "steps": 4}).encode())

        _, payload = self.capture(
            ("https://example.org/images", "m"),
            json.dumps({"data": [{"b64_json":
                        base64.b64encode(png_bytes()).decode()}]}).encode())
        self.assertEqual(payload, json.dumps(
            {"model": "m", "prompt": "a prompt", "size": "1024x1536",
             "response_format": "b64_json"}).encode())

    def test_seed_threaded_to_cloudflare_and_generic(self):
        _, payload = self.capture(
            ("https://api.cloudflare.com/client/v4/accounts/a/ai/run/"
             "@cf/black-forest-labs/flux-1-schnell",
             "@cf/black-forest-labs/flux-1-schnell"),
            json.dumps({"success": True, "result": {
                "image": base64.b64encode(png_bytes()).decode()}}).encode(),
            seed=42, reference_image=png_bytes(64, 64))
        # Seed applied; reference gracefully absent (unsupported here).
        self.assertEqual(json.loads(payload),
                         {"prompt": "a prompt", "steps": 4, "seed": 42})

        _, payload = self.capture(
            ("https://example.org/images", "m"),
            json.dumps({"data": [{"b64_json":
                        base64.b64encode(png_bytes()).decode()}]}).encode(),
            seed=42)
        self.assertEqual(json.loads(payload)["seed"], 42)

    def test_gemini_seed_and_reference_inline_part(self):
        reference = png_bytes(64, 64)
        response = json.dumps({"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png",
                            "data": base64.b64encode(png_bytes()).decode()}}]}}]}).encode()
        _, payload = self.capture(
            ("https://generativelanguage.googleapis.com/v1beta/models/"
             "gemini:generateContent", "gemini"),
            response, seed=7, reference_image=reference)
        body = json.loads(payload)
        self.assertEqual(body["generationConfig"]["seed"], 7)
        parts = body["contents"][0]["parts"]
        self.assertEqual(base64.b64decode(parts[0]["inlineData"]["data"]), reference)
        self.assertEqual(parts[1], {"text": "a prompt"})

    def test_support_matrix_and_validation(self):
        self.assertEqual(provider_conditioning_support(
            ("https://generativelanguage.googleapis.com/x:generateContent", "g")),
            {"seed": True, "reference_image": True})
        self.assertEqual(provider_conditioning_support(
            ("https://example.org/images", "m")),
            {"seed": True, "reference_image": False})
        self.assertEqual(provider_conditioning_support(None),
                         {"seed": False, "reference_image": False})
        for kwargs in ({"seed": -1}, {"seed": True}, {"seed": MAX_SEED + 1},
                       {"reference_image": b"not an image"}):
            with self.assertRaises(ValueError):
                generate_image("p", config=("https://example.org/i", "m"),
                               requester=lambda r: b"", **kwargs)


class PreproduceThreadingTests(unittest.TestCase):
    def test_fake_provider_receives_seed_and_reference_metadata_recorded(self):
        calls = []
        reference = png_bytes(64, 64)

        def fake(prompt, *, seed=None, reference_image=None):
            calls.append((seed, reference_image))
            return png_bytes()

        with tempfile.TemporaryDirectory() as root, \
                patch.dict("os.environ", {}, clear=True):
            result = preproduce(queue(**MARA), root, generator=fake,
                                reference_image=reference)
            row = result["assets"][0]
            self.assertTrue(calls and all(
                seed == row["character_seed"] and ref == reference
                for seed, ref in calls))
            record = row["character_conditioning"]
            self.assertEqual(record["character_seed"], row["character_seed"])
            self.assertEqual(record["reference_image_sha256"],
                             hashlib.sha256(reference).hexdigest())
            self.assertTrue(record["seed_applied"])
            self.assertTrue(record["reference_applied"])
            self.assertFalse(row["approved"])
            # Cache record carries the same reproducibility metadata.
            cached = [json.loads(p.read_text())
                      for p in (Path(root) / "requests").glob("*.json")]
            self.assertTrue(cached and all(
                c["character_conditioning"] == record for c in cached))
            # Second run hits cache without new provider calls.
            calls.clear()
            again = preproduce(queue(**MARA), root, generator=fake,
                               reference_image=reference)
            self.assertEqual(calls, [])
            self.assertEqual(again["assets"][0]["status"], "cached_review_only")
            self.assertEqual(again["assets"][0]["character_conditioning"], record)

    def test_legacy_prompt_only_generator_recorded_not_applied(self):
        with tempfile.TemporaryDirectory() as root, \
                patch.dict("os.environ", {}, clear=True):
            result = preproduce(queue(), root,
                                generator=lambda prompt: png_bytes(),
                                character_seed=123)
            record = result["assets"][0]["character_conditioning"]
            self.assertEqual(record["character_seed"], 123)
            self.assertFalse(record["seed_applied"])

    def test_default_preproduce_unchanged_no_conditioning(self):
        with tempfile.TemporaryDirectory() as root, \
                patch.dict("os.environ", {}, clear=True):
            result = preproduce(queue(), root,
                                generator=lambda prompt: png_bytes())
            self.assertTrue(all("character_conditioning" not in a
                                and "character_seed" not in a
                                for a in result["assets"]))

    def test_store_asset_metadata_default_absent(self):
        with tempfile.TemporaryDirectory() as root:
            plain = store_asset(png_bytes(), root, kind="scene", prompt="p")
            self.assertNotIn("character_conditioning", plain)
            record = conditioning_record(seed=5, seed_applied=True)
            seeded = store_asset(png_bytes(), root, kind="scene", prompt="p",
                                 conditioning=record)
            self.assertEqual(seeded["character_conditioning"], record)
        self.assertIsNone(conditioning_record())


class GapPreproductionThreadingTests(unittest.TestCase):
    def test_seed_threaded_and_recorded(self):
        packet = {
            "kind": "astra_independent_scene_artwork_review_packet",
            "semantic_quality": "not_verified",
            "automatic_image_generation": False, "automatic_approval": False,
            "publication_approval": False, "publication_triggered": False,
            "tasks": [{"content_id": "story-1", "scene_id": "s1",
                       "illustration_request": {
                           "status": "prepared_not_submitted",
                           "story_content_id": "story-1",
                           "review_scene_id": "s1",
                           "source_scene_ordinal": "001",
                           "story_visual_sha256": "a" * 64,
                           "prompt": "Mara opens a door.",
                           "continuity_status": "not_verified",
                           "provider_submitted": False,
                           "asset_generated": False}}]}
        calls = []

        def fake(prompt, *, seed=None, reference_image=None):
            calls.append(seed)
            return png_bytes()

        with tempfile.TemporaryDirectory() as root:
            result = preproduce_gap_packet(packet, root, execute=True,
                                           generator=fake, character_seed=99)
            self.assertEqual(calls, [99])
            record = result["assets"][0]["character_conditioning"]
            self.assertEqual(record["character_seed"], 99)
            self.assertTrue(record["seed_applied"])
            self.assertFalse(result["assets"][0]["approved"])


if __name__ == "__main__":
    unittest.main()
