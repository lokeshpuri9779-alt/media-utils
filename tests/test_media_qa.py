import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from astra_v2.media_qa import (
    DEFAULT_PROFILE, TARGET_PROFILE, parse_defect_log, parse_probe,
    summarize_frame_diffs, validate_media_file, validate_measured,
)


def measured(**overrides):
    base = {
        "video_streams": 1, "audio_streams": 1, "width": 1080, "height": 1920,
        "fps": 30.0, "duration_seconds": 42.0, "video_codec": "h264",
        "pixel_format": "yuv420p", "audio_codec": "aac",
        "audio_sample_rate": 48000, "audio_channels": 2,
    }
    base.update(overrides)
    return base


class ValidateMeasuredTests(unittest.TestCase):
    def test_current_production_profile_passes(self):
        result = validate_measured(measured(), DEFAULT_PROFILE)
        self.assertTrue(result["pass"], result["failures"])

    def test_target_profile_requires_60fps_and_55_to_60_seconds(self):
        result = validate_measured(measured(), TARGET_PROFILE)
        self.assertFalse(result["pass"])
        self.assertTrue(any(f.startswith("fps:") for f in result["failures"]))
        self.assertTrue(any(f.startswith("duration:") for f in result["failures"]))
        ok = validate_measured(
            measured(fps=60.0, duration_seconds=57.5), TARGET_PROFILE)
        self.assertTrue(ok["pass"], ok["failures"])

    def test_missing_facts_fail_closed(self):
        result = validate_measured({}, DEFAULT_PROFILE)
        self.assertFalse(result["pass"])
        self.assertIn("missing:width", result["failures"])
        self.assertIn("missing:video_codec", result["failures"])

    def test_wrong_resolution_and_codec_fail(self):
        result = validate_measured(
            measured(width=720, height=1280, video_codec="vp9"), DEFAULT_PROFILE)
        self.assertFalse(result["pass"])

    def test_low_sample_rate_warns_not_fails(self):
        result = validate_measured(
            measured(audio_sample_rate=24000), DEFAULT_PROFILE)
        self.assertTrue(result["pass"])
        self.assertTrue(result["warnings"])

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ValueError):
            validate_measured(measured(), "nope")


class ParseProbeTests(unittest.TestCase):
    def test_parses_streams_and_rational_fps(self):
        payload = {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080,
                 "height": 1920, "pix_fmt": "yuv420p", "avg_frame_rate": "60/1"},
                {"codec_type": "audio", "codec_name": "aac",
                 "sample_rate": "48000", "channels": 2},
            ],
            "format": {"duration": "57.500", "format_name": "mov,mp4"},
        }
        result = parse_probe(payload)
        self.assertEqual(result["fps"], 60.0)
        self.assertEqual(result["duration_seconds"], 57.5)
        self.assertEqual(result["audio_sample_rate"], 48000)


class ParseDefectLogTests(unittest.TestCase):
    def test_parses_black_freeze_silence_events(self):
        log = "\n".join([
            "[blackdetect @ 0x1] black_start:1.0 black_end:2.5 black_duration:1.5",
            "[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 3.0",
            "[freezedetect @ 0x2] lavfi.freezedetect.freeze_duration: 4.0",
            "[silencedetect @ 0x3] silence_start: 0",
            "[silencedetect @ 0x3] silence_end: 3.25 | silence_duration: 3.25",
        ])
        events = parse_defect_log(log)
        self.assertEqual(events["black"][0]["duration"], 1.5)
        self.assertEqual(events["freeze"][0]["duration"], 4.0)
        self.assertEqual(events["silence"][0]["duration"], 3.25)

    def test_clean_log_has_no_events(self):
        self.assertEqual(parse_defect_log("frame= 100 fps=30"),
                         {"black": [], "freeze": [], "silence": []})


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe required")
class ValidateMediaFileTests(unittest.TestCase):
    def _render(self, directory, name, video_source, audio_source, seconds=3):
        target = Path(directory) / name
        subprocess.run([
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", video_source,
            "-f", "lavfi", "-i", audio_source,
            "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-shortest", str(target),
        ], check=True, capture_output=True, text=True)
        return target

    def test_good_vertical_clip_passes_current_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = self._render(
                tmp, "good.mp4",
                "testsrc2=size=1080x1920:rate=30",
                "sine=frequency=440:sample_rate=48000")
            report = validate_media_file(clip, profile=DEFAULT_PROFILE)
            self.assertTrue(report["pass"], report["failures"])
            self.assertEqual(report["measured"]["width"], 1080)
            self.assertEqual(report["measured"]["fps"], 30.0)
            self.assertTrue(report["sha256"])
            self.assertFalse(report["publisher_eligible"])

    def test_black_silent_clip_fails_defect_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = self._render(
                tmp, "black.mp4",
                "color=c=black:size=1080x1920:rate=30",
                "anullsrc=channel_layout=stereo:sample_rate=48000")
            report = validate_media_file(clip, profile=DEFAULT_PROFILE)
            self.assertFalse(report["pass"])
            self.assertTrue(any(f.startswith("defect_")
                                for f in report["failures"]), report["failures"])

    def test_motion_enabled_reports_without_failing(self):
        # Banyan pilot wiring: motion measurement is report-only, so an
        # animated clip carries a motion summary and still passes.
        with tempfile.TemporaryDirectory() as tmp:
            clip = self._render(
                tmp, "motion.mp4",
                "testsrc2=size=1080x1920:rate=30",
                "sine=frequency=440:sample_rate=48000")
            report = validate_media_file(
                clip, profile=DEFAULT_PROFILE, motion_enabled=True)
            self.assertTrue(report["pass"], report["failures"])
            self.assertIsNotNone(report["motion"])
            self.assertGreater(report["motion"]["frames_compared"], 0)

    def test_missing_artifact_fails_closed(self):
        report = validate_media_file("/nonexistent/nope.mp4")
        self.assertFalse(report["pass"])
        self.assertIn("artifact_missing", report["failures"])


class MotionSummaryTests(unittest.TestCase):
    def test_near_static_production_sample_flagged(self):
        # Published near-static Short measured median diff 0.40 at 5 fps.
        result = summarize_frame_diffs([0.3, 0.4017, 0.5, 4.0])
        self.assertTrue(result["near_static"])
        self.assertEqual(result["frames_compared"], 4)

    def test_animated_sample_not_flagged(self):
        # Animated Banyan pilot measured median diff 4.37 at 5 fps.
        result = summarize_frame_diffs([3.0, 4.3743, 6.0])
        self.assertFalse(result["near_static"])
        self.assertEqual(result["median_frame_diff"], 4.3743)

    def test_empty_diffs_unknown_not_static(self):
        result = summarize_frame_diffs([])
        self.assertIsNone(result["near_static"])


if __name__ == "__main__":
    unittest.main()
