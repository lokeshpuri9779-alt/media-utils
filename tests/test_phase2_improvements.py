"""Phase 2: subtitle export, caption drift QA, retries, loudness, music seed."""
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from astra_v2.caption_timing_qa import compare_caption_timing
from astra_v2.media_qa import (
    DEFAULT_PROFILE, TARGET_PROFILE, parse_loudnorm_log, validate_media_file,
    validate_measured,
)
from astra_v2.retry import call_with_backoff
from astra_v2.subtitle_export import (
    format_srt, format_vtt, normalize_caption_rows, readability_warnings,
    write_subtitle_sidecars,
)

ROWS = [
    {"caption": "The river flowed uphill", "start": 0.0, "end": 1.6},
    {"caption": "toward the hidden peaks", "start": 1.6, "end": 3.25},
]


class SubtitleExportTests(unittest.TestCase):
    def test_srt_format(self):
        srt = format_srt(ROWS)
        self.assertIn("1\n00:00:00,000 --> 00:00:01,600\nThe river flowed uphill", srt)
        self.assertIn("2\n00:00:01,600 --> 00:00:03,250\ntoward the hidden peaks", srt)
        self.assertTrue(srt.endswith("\n"))

    def test_vtt_format_and_escaping(self):
        vtt = format_vtt([{"caption": "a < b & c --> d", "start": 61.5, "end": 63.0}])
        self.assertTrue(vtt.startswith("WEBVTT\n\n"))
        self.assertIn("00:01:01.500 --> 00:01:03.000", vtt)
        self.assertIn("a &lt; b &amp; c --&gt; d", vtt)

    def test_sidecar_dict_input_and_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "clip.mp4"
            result = write_subtitle_sidecars({"captions": ROWS}, media)
            self.assertTrue(Path(result["srt"]).is_file())
            self.assertTrue(Path(result["vtt"]).is_file())
            self.assertEqual(result["readability_warnings"], [])

    def test_invalid_rows_fail_closed(self):
        for bad in ([], [{"caption": "", "start": 0, "end": 1}],
                    [{"caption": "x", "start": 2, "end": 1}],
                    [{"caption": "x", "start": float("nan"), "end": 1}],
                    [{"caption": "x", "start": 0, "end": 2},
                     {"caption": "y", "start": 1, "end": 3}]):
            with self.assertRaises(ValueError):
                normalize_caption_rows(bad)

    def test_readability_warning(self):
        rows = [{"caption": "this caption is far too long to read quickly",
                 "start": 0.0, "end": 0.5}]
        self.assertTrue(readability_warnings(rows))


def word_timings(offset=0.0):
    words = "The river flowed uphill toward the hidden peaks".split()
    return [{"word": w, "start": round(offset + i * 0.4, 3),
             "end": round(offset + i * 0.4 + 0.35, 3)}
            for i, w in enumerate(words)]


class CaptionTimingQATests(unittest.TestCase):
    def test_aligned_captions_pass(self):
        rows = [{"caption": "The river flowed uphill", "start": 0.0, "end": 1.55},
                {"caption": "toward the hidden peaks", "start": 1.6, "end": 3.15}]
        result = compare_caption_timing(rows, word_timings())
        self.assertTrue(result["pass"], result["failures"])
        self.assertFalse(result["publisher_eligible"])

    def test_drift_beyond_threshold_flagged(self):
        rows = [{"caption": "The river flowed uphill", "start": 0.0, "end": 1.55},
                {"caption": "toward the hidden peaks", "start": 2.6, "end": 4.15}]
        result = compare_caption_timing(rows, word_timings())
        self.assertFalse(result["pass"])
        self.assertTrue(result["captions"][1]["flagged"])

    def test_word_mismatch_fails_closed(self):
        result = compare_caption_timing(ROWS, word_timings()[:-1])
        self.assertFalse(result["pass"])
        self.assertIn("word_sequence_mismatch", result["failures"][0])


class RetryTests(unittest.TestCase):
    def test_retries_then_succeeds_with_backoff(self):
        calls, delays = [], []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise OSError("transient")
            return "ok"

        result = call_with_backoff(flaky, attempts=3, base_delay_seconds=0.5,
                                   sleep=delays.append)
        self.assertEqual(result, "ok")
        self.assertEqual(delays, [0.5, 1.0])

    def test_non_retryable_and_exhaustion(self):
        with self.assertRaises(ValueError):
            call_with_backoff(lambda: (_ for _ in ()).throw(ValueError()),
                              retryable_exceptions=(OSError,), sleep=lambda s: None)
        calls = []

        def always_fail():
            calls.append(1)
            raise OSError("down")

        with self.assertRaises(OSError):
            call_with_backoff(always_fail, attempts=2, sleep=lambda s: None)
        self.assertEqual(len(calls), 2)

    def test_is_retryable_restricts(self):
        def http_404():
            raise urllib.error.HTTPError("u", 404, "no", None, None)

        with self.assertRaises(urllib.error.HTTPError):
            call_with_backoff(
                http_404, attempts=3, retryable_exceptions=(OSError,),
                is_retryable=lambda e: getattr(e, "code", 0) >= 500,
                sleep=lambda s: None)

    def test_icon_download_retries_transient_failure(self):
        from astra_v2 import free_icon_cache
        svg = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
        attempts = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return svg

        def urlopen(request, timeout=8):
            attempts.append(1)
            if len(attempts) < 3:
                raise OSError("transient")
            return Response()

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(free_icon_cache.urllib.request,
                                  "urlopen", urlopen), \
                mock.patch("astra_v2.retry.time.sleep", lambda s: None):
            manifest = free_icon_cache.download_icons(tmp, names=("cat",), limit=1)
        self.assertIn("cat", manifest)
        self.assertEqual(len(attempts), 3)


def measured(**overrides):
    base = {"video_streams": 1, "audio_streams": 1, "width": 1080,
            "height": 1920, "fps": 60.0, "duration_seconds": 57.5,
            "video_codec": "h264", "pixel_format": "yuv420p",
            "audio_codec": "aac", "audio_sample_rate": 48000,
            "audio_channels": 2}
    base.update(overrides)
    return base


class LoudnessTests(unittest.TestCase):
    def test_parse_loudnorm_log(self):
        log = ('[Parsed_loudnorm_0 @ 0x1]\n{\n"input_i" : "-14.25",\n'
               '"input_tp" : "-1.50",\n"input_lra" : "7.0"\n}\n')
        self.assertEqual(parse_loudnorm_log(log),
                         {"loudness_lufs": -14.25, "true_peak_dbtp": -1.5})
        self.assertIsNone(parse_loudnorm_log("no json here"))

    def test_target_profile_loudness_bounds_fail_closed(self):
        ok = validate_measured(
            measured(loudness_lufs=-14.0, true_peak_dbtp=-1.5), TARGET_PROFILE)
        self.assertTrue(ok["pass"], ok["failures"])
        quiet = validate_measured(
            measured(loudness_lufs=-23.0, true_peak_dbtp=-9.0), TARGET_PROFILE)
        self.assertFalse(quiet["pass"])
        hot = validate_measured(
            measured(loudness_lufs=-14.0, true_peak_dbtp=-0.2), TARGET_PROFILE)
        self.assertFalse(hot["pass"])

    def test_production_profile_loudness_report_only(self):
        result = validate_measured(
            measured(fps=30.0, duration_seconds=42.0, loudness_lufs=-23.0),
            DEFAULT_PROFILE)
        self.assertTrue(result["pass"], result["failures"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe required")
    def test_validate_media_file_measures_loudness(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-shortest", str(clip),
            ], check=True, capture_output=True, text=True)
            report = validate_media_file(clip, profile=DEFAULT_PROFILE)
            self.assertIsNotNone(report["loudness"], report)
            self.assertIn("loudness_lufs", report["loudness"])
            self.assertFalse(report["publisher_eligible"])


try:
    import studio_renderer as _studio  # noqa: F401
    _STUDIO_AVAILABLE = True
except Exception:
    _STUDIO_AVAILABLE = False


@unittest.skipUnless(_STUDIO_AVAILABLE, "studio_renderer deps required")
class MusicSeedTests(unittest.TestCase):
    def _plan(self, speech):
        import numpy as np
        import studio_renderer as studio
        return [{"speech": speech, "headline": "H",
                 "audio": np.ones(studio.RATE, dtype=np.float32) * 0.1,
                 "start": 0.0, "voice_start": 0.08, "end": 2.0}]

    def test_seed_deterministic_per_story_and_varies(self):
        import studio_renderer as studio
        a = studio.music_seed_for_plan(self._plan("story one"), "space")
        b = studio.music_seed_for_plan(self._plan("story one"), "space")
        c = studio.music_seed_for_plan(self._plan("story two"), "space")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_same_story_same_bed_different_story_different_bed(self):
        import studio_renderer as studio
        with tempfile.TemporaryDirectory() as tmp:
            outputs = []
            for index, speech in enumerate(
                    ("story one narration", "story one narration",
                     "a completely different story")):
                path = Path(tmp) / f"mix{index}.wav"
                report = studio.score_audio(self._plan(speech), 2.0, "space", path)
                outputs.append((path.read_bytes(), report["music_seed"]))
            self.assertEqual(outputs[0], outputs[1])
            self.assertNotEqual(outputs[0][0], outputs[2][0])


if __name__ == "__main__":
    unittest.main()
