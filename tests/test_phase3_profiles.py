"""Phase 3 item 1: opt-in volume+retention profiles (45-60s, 30fps).

Additive only: the media-QA volume profile and the caption 45-60 profile
must be selectable explicitly without changing any production default or
any signed/existing profile.
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from astra_v2 import media_qa
from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, LOKI_SHORT_MAX_60, PUBLISHER_ANY_DURATION,
    PUBLISHER_SHORT, PUBLISHER_SHORT_45_60, PUBLISHER_SHORT_55_60,
    PROFILES as CAPTION_PROFILES, profile_for, validate_duration_profile,
)
from astra_v2.media_qa import (
    DEFAULT_PROFILE, PROFILES as MEDIA_PROFILES, TARGET_PROFILE,
    VOLUME_PROFILE, main, validate_media_file, validate_measured,
)


def measured(**overrides):
    """Measured facts matching the volume profile (cf. test_media_qa.py)."""
    base = {
        "video_streams": 1, "audio_streams": 1, "width": 1080, "height": 1920,
        "fps": 30.0, "duration_seconds": 52.5, "video_codec": "h264",
        "pixel_format": "yuv420p", "audio_codec": "aac",
        "audio_sample_rate": 48000, "audio_channels": 2,
        "loudness_lufs": -14.0, "true_peak_dbtp": -1.5,
    }
    base.update(overrides)
    return base


class VolumeMediaProfileTests(unittest.TestCase):
    def test_profile_exists_with_exact_bounds(self):
        self.assertEqual(
            VOLUME_PROFILE, "shorts_volume_1080x1920_30fps_45_60_v1")
        self.assertEqual(MEDIA_PROFILES[VOLUME_PROFILE], {
            "width": 1080, "height": 1920, "fps": 30.0, "fps_tolerance": 0.01,
            "min_duration_seconds": 45.0, "min_inclusive": True,
            "max_duration_seconds": 60.0, "max_inclusive": True,
            "video_codec": "h264", "pixel_format": "yuv420p",
            "audio_codec": "aac",
            "loudness_min_lufs": -16.0, "loudness_max_lufs": -12.0,
            "true_peak_max_dbtp": -1.0,
        })
        # Loudness bounds are exactly the target profile's bounds.
        target = MEDIA_PROFILES[TARGET_PROFILE]
        volume = MEDIA_PROFILES[VOLUME_PROFILE]
        for key in ("loudness_min_lufs", "loudness_max_lufs",
                    "true_peak_max_dbtp"):
            self.assertEqual(volume[key], target[key])

    def test_duration_boundaries_inclusive(self):
        for duration in (45.0, 52.5, 60.0):
            with self.subTest(duration=duration):
                result = validate_measured(
                    measured(duration_seconds=duration), VOLUME_PROFILE)
                self.assertTrue(result["pass"], result["failures"])
        for duration in (44.9, 60.1):
            with self.subTest(duration=duration):
                result = validate_measured(
                    measured(duration_seconds=duration), VOLUME_PROFILE)
                self.assertFalse(result["pass"])
                self.assertTrue(any(f.startswith("duration:")
                                    for f in result["failures"]))

    def test_fps_and_resolution_enforced(self):
        ok = validate_measured(measured(fps=30.0), VOLUME_PROFILE)
        self.assertTrue(ok["pass"], ok["failures"])
        for overrides, prefix in (
                ({"fps": 60.0}, "fps:"),
                ({"fps": 24.0}, "fps:"),
                ({"width": 720, "height": 1280}, "resolution:"),
                ({"width": 1920, "height": 1080}, "resolution:")):
            with self.subTest(overrides=overrides):
                result = validate_measured(measured(**overrides), VOLUME_PROFILE)
                self.assertFalse(result["pass"])
                self.assertTrue(any(f.startswith(prefix)
                                    for f in result["failures"]),
                                result["failures"])

    def test_loudness_bounds_fail_closed(self):
        # In-bounds, including exact edges, passes (cf. phase 2 loudness tests).
        for loudness, peak in ((-16.0, -1.0), (-14.0, -1.5), (-12.0, -1.0)):
            with self.subTest(loudness=loudness, peak=peak):
                result = validate_measured(
                    measured(loudness_lufs=loudness, true_peak_dbtp=peak),
                    VOLUME_PROFILE)
                self.assertTrue(result["pass"], result["failures"])
        # Out-of-bounds loudness or true peak fails.
        for overrides, prefix in (
                ({"loudness_lufs": -16.1}, "loudness:"),
                ({"loudness_lufs": -23.0, "true_peak_dbtp": -9.0}, "loudness:"),
                ({"loudness_lufs": -11.9}, "loudness:"),
                ({"true_peak_dbtp": -0.9}, "true_peak:"),
                ({"true_peak_dbtp": -0.2}, "true_peak:")):
            with self.subTest(overrides=overrides):
                result = validate_measured(measured(**overrides), VOLUME_PROFILE)
                self.assertFalse(result["pass"])
                self.assertTrue(any(f.startswith(prefix)
                                    for f in result["failures"]),
                                result["failures"])

    def test_unmeasurable_loudness_fails_closed_for_volume_profile(self):
        # validate_media_file must fail (not warn) when loudness cannot be
        # measured under a profile declaring bounds, while the production
        # default stays report-only.
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"\0" * 10_001)
            facts = measured()
            facts.pop("loudness_lufs")
            facts.pop("true_peak_dbtp")
            with mock.patch.object(media_qa, "probe_media",
                                   return_value=dict(facts)), \
                    mock.patch.object(
                        media_qa, "measure_loudness",
                        side_effect=media_qa.MediaQAError(
                            "loudness_unmeasurable")):
                volume = validate_media_file(
                    clip, profile=VOLUME_PROFILE, defect_scan_enabled=False)
                default = validate_media_file(
                    clip, profile=DEFAULT_PROFILE, defect_scan_enabled=False)
        self.assertFalse(volume["pass"])
        self.assertIn("loudness_unmeasurable", volume["failures"])
        self.assertFalse(volume["publisher_eligible"])
        self.assertTrue(default["pass"], default["failures"])
        self.assertIn("loudness_unmeasurable", default["warnings"])

    def test_cli_profile_accepts_volume_profile(self):
        # --profile choices come from PROFILES, so the new profile is
        # accepted automatically; a missing artifact still fails closed
        # (exit 1) rather than being rejected by argparse (exit 2).
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["/nonexistent/nope.mp4", "--profile", VOLUME_PROFILE])
        self.assertEqual(code, 1)


class PublisherShort4560CaptionProfileTests(unittest.TestCase):
    def test_profile_exists_with_exact_bounds(self):
        self.assertEqual(PUBLISHER_SHORT_45_60, "publisher_short_45_60_v1")
        self.assertEqual(CAPTION_PROFILES[PUBLISHER_SHORT_45_60],
                         (45.0, 60.0, True, True))

    def test_duration_boundaries_inclusive(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT_45_60}
        self.assertEqual(profile_for(candidate), PUBLISHER_SHORT_45_60)
        for duration in (45.0, 52.5, 60.0):
            with self.subTest(duration=duration):
                result = validate_duration_profile(candidate, duration)
                self.assertTrue(result["within_profile"])
                self.assertEqual(result["minimum_seconds"], 45.0)
                self.assertEqual(result["maximum_seconds"], 60.0)
                self.assertTrue(result["minimum_inclusive"])
                self.assertTrue(result["maximum_inclusive"])
                self.assertFalse(result["production_approved"])
                self.assertFalse(result["publisher_eligible"])
        for duration in (44.9, 60.1):
            with self.subTest(duration=duration):
                result = validate_duration_profile(candidate, duration)
                self.assertFalse(result["within_profile"])
                self.assertFalse(result["publisher_eligible"])


class ExistingDefaultsUnchangedTests(unittest.TestCase):
    def test_media_qa_defaults_and_existing_profiles_unchanged(self):
        self.assertEqual(DEFAULT_PROFILE, "shorts_1080x1920_30fps_max60_v1")
        self.assertEqual(TARGET_PROFILE,
                         "shorts_target_1080x1920_60fps_55_60_v1")
        self.assertNotEqual(DEFAULT_PROFILE, VOLUME_PROFILE)
        # Production default: 30fps, <=60s, no loudness bounds (report-only).
        default = MEDIA_PROFILES[DEFAULT_PROFILE]
        self.assertEqual(default["fps"], 30.0)
        self.assertEqual(default["min_duration_seconds"], 0.0)
        self.assertFalse(default["min_inclusive"])
        self.assertEqual(default["max_duration_seconds"], 60.0)
        self.assertTrue(default["max_inclusive"])
        self.assertNotIn("loudness_min_lufs", default)
        # Target profile untouched.
        target = MEDIA_PROFILES[TARGET_PROFILE]
        self.assertEqual(target["fps"], 60.0)
        self.assertEqual(
            (target["min_duration_seconds"], target["max_duration_seconds"]),
            (55.0, 60.0))
        # Default verdict still passes a short 30fps clip the volume
        # profile would reject on duration.
        short = measured(duration_seconds=42.0)
        self.assertTrue(validate_measured(short)["pass"])
        self.assertFalse(validate_measured(short, VOLUME_PROFILE)["pass"])

    def test_caption_defaults_and_signed_profiles_unchanged(self):
        # Absent profile still means legacy review, never the new profile.
        self.assertEqual(profile_for({}), LEGACY_REVIEW)
        self.assertNotEqual(LEGACY_REVIEW, PUBLISHER_SHORT_45_60)
        # Every pre-existing (incl. signed) profile keeps its exact bounds.
        self.assertEqual(CAPTION_PROFILES[LEGACY_REVIEW],
                         (28.0, 40.0, True, True))
        self.assertEqual(CAPTION_PROFILES[PUBLISHER_SHORT],
                         (45.0, 65.0, False, False))
        self.assertEqual(CAPTION_PROFILES[PUBLISHER_SHORT_55_60],
                         (55.0, 60.0, True, True))
        self.assertEqual(CAPTION_PROFILES[PUBLISHER_ANY_DURATION],
                         (0.0, 60.0, False, False))
        self.assertEqual(CAPTION_PROFILES[LOKI_SHORT_MAX_60],
                         (0.0, 60.0, False, True))


if __name__ == "__main__":
    unittest.main()
