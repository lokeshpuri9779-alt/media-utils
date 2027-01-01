"""Caption-lane ASR QA wiring: fake adapter only, no model download."""
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from astra_v2.caption_asr_qa import (
    AsrUnavailable, FasterWhisperWordTimestampAdapter, main,
    run_caption_asr_qa, run_caption_lane_asr_qa,
)

ROWS = [
    {"caption": "The river flowed uphill", "start": 0.0, "end": 1.55},
    {"caption": "toward the hidden peaks", "start": 1.6, "end": 3.15},
]
WORDS = "The river flowed uphill toward the hidden peaks".split()


def timings(offset=0.0, words=WORDS):
    return [{"word": w, "start": round(offset + i * 0.4, 3),
             "end": round(offset + i * 0.4 + 0.35, 3)}
            for i, w in enumerate(words)]


class FakeAdapter:
    name = "fake-asr"

    def __init__(self, result=None, error=None):
        self.result = timings() if result is None else result
        self.error = error
        self.calls = []

    def transcribe_words(self, audio_path):
        self.calls.append(str(audio_path))
        if self.error is not None:
            raise self.error
        return self.result


class CaptionAsrQaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audio = Path(self.tmp.name) / "narration.wav"
        self.audio.write_bytes(b"RIFFfake")

    def tearDown(self):
        self.tmp.cleanup()

    def assert_report_only(self, report):
        self.assertTrue(report["report_only"])
        self.assertFalse(report["blocking"])
        self.assertFalse(report["publisher_eligible"])

    def test_aligned_asr_passes(self):
        report = run_caption_asr_qa(self.audio, ROWS, adapter=FakeAdapter())
        self.assertEqual(report["status"], "pass", report)
        self.assertTrue(report["pass"])
        self.assertTrue(report["available"])
        self.assertEqual(report["drift"]["max_abs_drift_seconds"], 0.0)
        self.assert_report_only(report)

    def test_sidecar_dict_manifest_and_object_rows(self):
        objects = [types.SimpleNamespace(**row) for row in timings()]
        report = run_caption_asr_qa(
            self.audio, {"captions": ROWS}, adapter=FakeAdapter(objects))
        self.assertEqual(report["status"], "pass", report)

    def test_drift_beyond_threshold_fails(self):
        rows = [ROWS[0], {"caption": ROWS[1]["caption"],
                          "start": 2.6, "end": 4.15}]
        report = run_caption_asr_qa(self.audio, rows, adapter=FakeAdapter())
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["pass"])
        self.assertIn("caption_1_drift", report["failures"][0])
        self.assert_report_only(report)

    def test_word_mismatch_fails_closed(self):
        report = run_caption_asr_qa(
            self.audio, ROWS, adapter=FakeAdapter(timings(words=WORDS[:-1])))
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["pass"])
        self.assertIn("word_sequence_mismatch", report["failures"][0])

    def test_empty_asr_output_fails_closed(self):
        report = run_caption_asr_qa(
            self.audio, ROWS, adapter=FakeAdapter([]))
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["pass"])
        self.assertIn("word_timings_invalid", report["failures"][0])

    def test_unavailable_adapter_is_not_a_pass(self):
        adapter = FakeAdapter(error=AsrUnavailable(
            "faster_whisper_not_installed"))
        report = run_caption_asr_qa(self.audio, ROWS, adapter=adapter)
        self.assertEqual(report["status"], "unavailable")
        self.assertFalse(report["pass"])
        self.assertFalse(report["available"])
        self.assertEqual(report["reason"], "faster_whisper_not_installed")
        self.assert_report_only(report)

    def test_asr_crash_is_unavailable_not_caption_failure(self):
        report = run_caption_asr_qa(
            self.audio, ROWS, adapter=FakeAdapter(error=RuntimeError("boom")))
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["reason"], "asr_error:RuntimeError")
        self.assertFalse(report["pass"])

    def test_missing_audio_and_invalid_manifest_fail_closed(self):
        adapter = FakeAdapter()
        report = run_caption_asr_qa(
            Path(self.tmp.name) / "nope.wav", ROWS, adapter=adapter)
        self.assertEqual((report["status"], report["reason"]),
                         ("unavailable", "audio_missing"))
        self.assertEqual(adapter.calls, [])
        report = run_caption_asr_qa(self.audio, [], adapter=adapter)
        self.assertEqual(report["status"], "fail")
        self.assertIn("manifest_invalid", report["failures"][0])
        self.assertEqual(adapter.calls, [])  # no ASR spend on bad manifest

    def test_lane_hook_is_cheap_unavailable_until_opted_in(self):
        report = run_caption_lane_asr_qa(self.audio, ROWS, env={})
        self.assertEqual((report["status"], report["reason"]),
                         ("unavailable", "asr_qa_not_enabled"))
        self.assertFalse(report["pass"])
        # Explicit adapter is the opt-in; env opt-in uses the default
        # adapter, which here is faked at the package check (no download).
        report = run_caption_lane_asr_qa(
            self.audio, ROWS, adapter=FakeAdapter(), env={})
        self.assertEqual(report["status"], "pass")
        with mock.patch.object(FasterWhisperWordTimestampAdapter,
                               "package_available", return_value=False):
            report = run_caption_lane_asr_qa(
                self.audio, ROWS, env={"ASTRA_CAPTION_ASR_QA": "1"})
        self.assertEqual((report["status"], report["reason"]),
                         ("unavailable", "faster_whisper_not_installed"))


class FasterWhisperAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audio = Path(self.tmp.name) / "narration.wav"
        self.audio.write_bytes(b"RIFFfake")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_package_is_unavailable_without_import(self):
        adapter = FasterWhisperWordTimestampAdapter()
        with mock.patch.object(FasterWhisperWordTimestampAdapter,
                               "package_available", return_value=False):
            with self.assertRaises(AsrUnavailable) as ctx:
                adapter.transcribe_words(self.audio)
        self.assertEqual(ctx.exception.reason, "faster_whisper_not_installed")

    def test_fake_module_loads_local_only_and_word_timestamps(self):
        seen = {}

        class FakeModel:
            def __init__(self, model_size, **kwargs):
                seen["model"] = (model_size, kwargs)

            def transcribe(self, path, **kwargs):
                seen["transcribe"] = (path, kwargs)
                words = [types.SimpleNamespace(
                    word=f" {row['word']}", start=row["start"],
                    end=row["end"]) for row in timings()]
                return [types.SimpleNamespace(words=words)], None

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = FakeModel
        adapter = FasterWhisperWordTimestampAdapter()
        with mock.patch.dict(sys.modules, {"faster_whisper": fake}), \
                mock.patch.object(FasterWhisperWordTimestampAdapter,
                                  "package_available", return_value=True):
            words = adapter.transcribe_words(self.audio)
        self.assertEqual(seen["model"][0], "tiny.en")
        self.assertTrue(seen["model"][1]["local_files_only"])
        self.assertTrue(seen["transcribe"][1]["word_timestamps"])
        self.assertFalse(seen["transcribe"][1]["vad_filter"])
        report = run_caption_asr_qa(
            self.audio, ROWS, adapter=FakeAdapter(words))
        self.assertEqual(report["status"], "pass", report)

    def test_uncached_model_is_unavailable_not_a_download(self):
        class FakeModel:
            def __init__(self, *args, **kwargs):
                raise OSError("not in cache")

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = FakeModel
        with mock.patch.dict(sys.modules, {"faster_whisper": fake}), \
                mock.patch.object(FasterWhisperWordTimestampAdapter,
                                  "package_available", return_value=True):
            report = run_caption_asr_qa(
                self.audio, ROWS,
                adapter=FasterWhisperWordTimestampAdapter())
        self.assertEqual(report["status"], "unavailable")
        self.assertTrue(report["reason"].startswith(
            "faster_whisper_model_unavailable"))
        self.assertFalse(report["pass"])

    def test_cli_reports_unavailable_and_exits_nonzero(self):
        manifest = Path(self.tmp.name) / "clip.captions.json"
        manifest.write_text(json.dumps({"captions": ROWS}), encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(FasterWhisperWordTimestampAdapter,
                               "package_available", return_value=False), \
                redirect_stdout(out):
            code = main(["--audio", str(self.audio),
                         "--manifest", str(manifest)])
        self.assertEqual(code, 1)
        report = json.loads(out.getvalue())
        self.assertEqual(report["status"], "unavailable")
        self.assertFalse(report["publisher_eligible"])


class RendererWiringTests(unittest.TestCase):
    def test_renderer_records_asr_qa_in_sidecar(self):
        source = (Path(__file__).resolve().parents[1]
                  / "astra_v2" / "caption_only_renderer.py").read_text(
                      encoding="utf-8")
        self.assertIn("run_caption_lane_asr_qa(\n            concat_path, manifest)",
                      source)
        self.assertIn('sidecar["caption_asr_qa"]', source)
        self.assertIn('"caption_asr_qa_status"', source)


if __name__ == "__main__":
    unittest.main()
