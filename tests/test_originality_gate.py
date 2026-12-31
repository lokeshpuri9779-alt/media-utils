import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from astra_v2.originality_gate import (
    DEFAULT_MAX_HAMMING_DISTANCE,
    OriginalityBlockedError,
    check_originality,
    fingerprint_frames,
    fingerprint_from_hashes,
    load_reference_set,
    save_reference_set,
)

ROOT = Path(__file__).resolve().parents[1]
ALL_ONES = (1 << 64) - 1


def scene_a():
    im = Image.new("RGB", (360, 640), "#101828")
    draw = ImageDraw.Draw(im)
    draw.ellipse((40, 220, 180, 420), fill="white")
    draw.rectangle((220, 260, 330, 380), fill="#4060a0")
    return im


def scene_b():
    im = Image.new("RGB", (360, 640), "#e8e0c8")
    draw = ImageDraw.Draw(im)
    draw.rectangle((30, 240, 150, 430), fill="#182030")
    draw.ellipse((200, 200, 340, 450), fill="#a03028")
    return im


def scene_c():
    im = Image.new("RGB", (360, 640), "#101828")
    draw = ImageDraw.Draw(im)
    for x in range(0, 360, 30):
        fill = "white" if (x // 30) % 2 else "#203040"
        draw.rectangle((x, 180, x + 15, 470), fill=fill)
    return im


class OriginalityGateTests(unittest.TestCase):
    def reference(self):
        return [fingerprint_frames([scene_a(), scene_b()],
                                   content_id="published-1",
                                   timestamps=[5.0, 25.0])]

    def test_identical_frames_blocked_report_only_by_default(self):
        verdict = check_originality([scene_a(), scene_b()], self.reference(),
                                    content_id="candidate-1")
        self.assertTrue(verdict["blocked"])
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["status"], "blocked")
        self.assertEqual(verdict["mode"], "report_only")
        self.assertEqual(verdict["reasons"], ["near_duplicate_reference"])
        self.assertEqual(verdict["matches"][0]["matched_frames"], 2)
        self.assertEqual(
            verdict["matches"][0]["frame_matches"][0]["hamming_distance"], 0)
        # The gate never grants publish eligibility, even when it passes.
        self.assertFalse(verdict["publisher_eligible"])
        self.assertFalse(verdict["publication_approval"])
        json.dumps(verdict)  # fully JSON-serialisable

    def test_clearly_different_frames_pass(self):
        candidate = [scene_c(), ImageOps.invert(scene_a().convert("RGB"))]
        verdict = check_originality(candidate, self.reference(),
                                    content_id="candidate-2")
        self.assertFalse(verdict["blocked"])
        self.assertEqual(verdict["status"], "pass")
        self.assertGreater(
            verdict["closest_reference"]["closest_hamming_distance"],
            DEFAULT_MAX_HAMMING_DISTANCE)
        self.assertFalse(verdict["publisher_eligible"])

    def test_threshold_boundary_with_precomputed_hashes(self):
        candidate = fingerprint_from_hashes([0, 0xFF00000000000000],
                                            content_id="candidate")
        six_bits = (1 << DEFAULT_MAX_HAMMING_DISTANCE) - 1
        at_threshold = [fingerprint_from_hashes(
            [six_bits, 0xFF00000000000000 ^ six_bits], content_id="ref")]
        self.assertTrue(check_originality(candidate, at_threshold)["blocked"])

        seven_bits = (1 << (DEFAULT_MAX_HAMMING_DISTANCE + 1)) - 1
        past_threshold = [fingerprint_from_hashes(
            [seven_bits, 0xFF00000000000000 ^ seven_bits], content_id="ref")]
        self.assertFalse(
            check_originality(candidate, past_threshold)["blocked"])
        # The threshold is configurable in both directions.
        self.assertTrue(check_originality(
            candidate, past_threshold,
            max_hamming_distance=DEFAULT_MAX_HAMMING_DISTANCE + 1)["blocked"])
        self.assertFalse(check_originality(
            candidate, at_threshold,
            max_hamming_distance=DEFAULT_MAX_HAMMING_DISTANCE - 1)["blocked"])

    def test_single_matching_frame_is_partial_not_blocked(self):
        candidate = fingerprint_from_hashes(
            [0, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0x3333333333333333])
        reference = [fingerprint_from_hashes([0, ALL_ONES],
                                             content_id="ref")]
        verdict = check_originality(candidate, reference)
        self.assertFalse(verdict["blocked"])
        self.assertIn("partial_frame_match", verdict["flags"])
        self.assertEqual(verdict["matches"][0]["matched_frames"], 1)
        self.assertEqual(verdict["matches"][0]["required_matches"], 2)

    def test_empty_reference_passes_but_flagged(self):
        for references in (None, [], {"fingerprints": []}):
            verdict = check_originality([scene_a(), scene_b()], references)
            self.assertFalse(verdict["blocked"])
            self.assertEqual(verdict["status"], "pass")
            self.assertIn("no_reference", verdict["flags"])
        # Even enforce mode does not raise on an empty reference set.
        verdict = check_originality([scene_a(), scene_b()], [],
                                    report_only=False)
        self.assertEqual(verdict["mode"], "enforce")
        self.assertFalse(verdict["blocked"])

    def test_malformed_input_fails_closed(self):
        reference = self.reference()
        bad_candidates = [
            [],
            [object(), scene_a()],
            [1 << 64, 0],                      # hash out of range
            [True, 0],                         # bool is not a hash
            ["/nonexistent/frame.png", scene_a()],
            [Image.new("RGB", (10, 10)), scene_a()],  # frame too small
            "not-a-list",
        ]
        for candidate in bad_candidates:
            with self.subTest(candidate=type(candidate).__name__):
                verdict = check_originality(candidate, reference)
                self.assertTrue(verdict["blocked"])
                self.assertIn("malformed_input", verdict["flags"])
                self.assertFalse(verdict["publisher_eligible"])
                with self.assertRaises(OriginalityBlockedError):
                    check_originality(candidate, reference,
                                      report_only=False)
        bad_references = [
            [{"frames": [{"dhash": "not-hex"}]}],
            [{"algorithm": "some_other_hash", "hashes": [0, 1]}],
            [{"frames": []}],
            "not-a-reference-set",
        ]
        for references in bad_references:
            with self.subTest(references=repr(references)[:40]):
                verdict = check_originality([scene_a(), scene_b()], references)
                self.assertTrue(verdict["blocked"])
                self.assertIn("malformed_input", verdict["flags"])
        # Malformed configuration and timestamps also fail closed.
        self.assertTrue(check_originality(
            [scene_a()], reference, max_hamming_distance=65)["blocked"])
        self.assertTrue(check_originality(
            [scene_a()], reference, min_matching_frames=0)["blocked"])
        self.assertTrue(check_originality(
            [scene_a(), scene_b()], reference,
            timestamps=[10.0])["blocked"])
        self.assertTrue(check_originality(
            [scene_a(), scene_b()], reference,
            timestamps=[10.0, 10.0])["blocked"])

    def test_enforce_mode_raises_with_verdict(self):
        with self.assertRaises(OriginalityBlockedError) as caught:
            check_originality([scene_a(), scene_b()], self.reference(),
                              report_only=False)
        verdict = caught.exception.verdict
        self.assertTrue(verdict["blocked"])
        self.assertEqual(verdict["mode"], "enforce")
        self.assertFalse(verdict["publisher_eligible"])
        # A clear candidate returns normally in enforce mode.
        verdict = check_originality([scene_c(), scene_c()], self.reference(),
                                    report_only=False)
        self.assertFalse(verdict["blocked"])

    def test_self_reference_excluded(self):
        reference = self.reference()
        verdict = check_originality([scene_a(), scene_b()], reference,
                                    content_id="published-1")
        self.assertFalse(verdict["blocked"])
        self.assertIn("self_reference_excluded", verdict["flags"])
        self.assertIn("no_reference", verdict["flags"])

    def test_fingerprint_inputs_and_json_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            paths = []
            for index, frame in enumerate((scene_a(), scene_b())):
                path = tmp / f"frame{index}.png"
                frame.save(path)
                paths.append(path)
            from_paths = fingerprint_frames(paths, content_id="published-1",
                                            timestamps=[5.0, 25.0])
            from_images = fingerprint_frames([scene_a(), scene_b()],
                                             content_id="published-1",
                                             timestamps=[5.0, 25.0])
            self.assertEqual(from_paths, from_images)
            json.dumps(from_paths)

            refs_path = tmp / "refs.json"
            payload = save_reference_set(refs_path, [from_paths])
            self.assertEqual(json.loads(refs_path.read_text()), payload)
            loaded = load_reference_set(refs_path)
            self.assertEqual(loaded, [from_paths])
            verdict = check_originality([scene_a(), scene_b()], loaded,
                                        content_id="candidate-1")
            self.assertTrue(verdict["blocked"])

            # A malformed reference file is an error, never an empty set.
            refs_path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_reference_set(refs_path)
            with self.assertRaises(ValueError):
                load_reference_set(tmp / "missing.json")

    def test_hash_hex_preserves_leading_zeros(self):
        fingerprint = fingerprint_from_hashes([0, 1, "00000000000000ff"])
        self.assertEqual(
            [frame["dhash"] for frame in fingerprint["frames"]],
            ["0000000000000000", "0000000000000001", "00000000000000ff"])

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "astra_v2.originality_gate", *args],
            cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_cli_report_only_vs_enforce_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            same, different = [], []
            for index, frame in enumerate((scene_a(), scene_b())):
                path = tmp / f"same{index}.png"
                frame.save(path)
                same.append(str(path))
            for index, frame in enumerate((scene_c(), scene_c())):
                path = tmp / f"diff{index}.png"
                frame.save(path)
                different.append(str(path))
            refs = tmp / "refs.json"
            save_reference_set(refs, self.reference())

            # Report-only: blocked verdict, exit 0.
            result = self.run_cli("check", "--frames", *same,
                                  "--reference", str(refs),
                                  "--content-id", "candidate-1")
            self.assertEqual(result.returncode, 0, result.stderr)
            verdict = json.loads(result.stdout)
            self.assertTrue(verdict["blocked"])
            self.assertFalse(verdict["publisher_eligible"])

            # Enforce: same block, exit 1.
            result = self.run_cli("check", "--frames", *same,
                                  "--reference", str(refs),
                                  "--content-id", "candidate-1", "--enforce")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertTrue(json.loads(result.stdout)["blocked"])

            # Enforce with clearly different frames: exit 0.
            result = self.run_cli("check", "--frames", *different,
                                  "--reference", str(refs), "--enforce")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(json.loads(result.stdout)["blocked"])

            # No reference flag: pass, flagged no_reference, even enforced.
            result = self.run_cli("check", "--frames", *same, "--enforce")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("no_reference", json.loads(result.stdout)["flags"])

            # Malformed reference file fails closed in both modes.
            refs.write_text("{not json", encoding="utf-8")
            result = self.run_cli("check", "--frames", *same,
                                  "--reference", str(refs))
            self.assertEqual(result.returncode, 0, result.stderr)
            verdict = json.loads(result.stdout)
            self.assertTrue(verdict["blocked"])
            self.assertIn("malformed_input", verdict["flags"])
            result = self.run_cli("check", "--frames", *same,
                                  "--reference", str(refs), "--enforce")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertTrue(json.loads(result.stdout)["blocked"])

            # Fingerprint subcommand emits a usable fingerprint.
            result = self.run_cli("fingerprint", "--frames", *same,
                                  "--content-id", "candidate-1")
            self.assertEqual(result.returncode, 0, result.stderr)
            fingerprint = json.loads(result.stdout)
            self.assertEqual(len(fingerprint["frames"]), 2)


if __name__ == "__main__":
    unittest.main()
