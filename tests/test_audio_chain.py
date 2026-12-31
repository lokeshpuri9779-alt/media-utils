"""Audio chain: narration text, silence/levels, ducking, mastering, QA."""
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

# studio_renderer imports httpx/imageio_ffmpeg at module load; stub when the
# light local env lacks them (CI installs the real pins).
for _name in ("httpx",):
    sys.modules.setdefault(_name, types.ModuleType(_name))
if "imageio_ffmpeg" not in sys.modules:
    try:
        import imageio_ffmpeg  # noqa: F401
    except ImportError:
        _stub = types.ModuleType("imageio_ffmpeg")
        _stub.get_ffmpeg_exe = lambda: shutil.which("ffmpeg") or "ffmpeg"
        sys.modules["imageio_ffmpeg"] = _stub

from astra_v2.audio_master import (
    build_linear_filter, normalize_audio_file, parse_loudnorm_measurement,
    single_pass_filter)
from astra_v2.audio_mix import (
    compress_silence, ducking_envelope, normalize_speech_rms, peak_dbfs,
    rms_dbfs, silence_gaps, soft_cap, trim_silence)
from astra_v2.audio_qa import analyze_mix_wav, analyze_plan_audio
from astra_v2.narration_text import (
    estimate_speech_seconds, fit_voice_speed, number_to_words,
    prepare_for_tts, split_long_sentence)

RATE = 24000


def tone(seconds, amplitude=0.3, freq=220):
    t = np.arange(int(seconds * RATE)) / RATE
    return (np.sin(2 * np.pi * freq * t) * amplitude).astype(np.float32)


class NarrationTextTests(unittest.TestCase):
    def test_numbers_years_currency_percent(self):
        self.assertEqual(number_to_words(42), "forty-two")
        self.assertEqual(number_to_words(1_250), "one thousand two hundred fifty")
        spoken = prepare_for_tts("In 2027, Dr. Rao earned ₹500, up 25%!")
        self.assertIn("twenty twenty-seven", spoken)
        self.assertIn("Doctor Rao", spoken)
        self.assertIn("five hundred rupees", spoken)
        self.assertIn("twenty-five percent", spoken)

    def test_decimal_acronym_and_cues(self):
        spoken = prepare_for_tts("[excited] The AI hit 3.14 exactly!!")
        self.assertNotIn("excited", spoken)
        self.assertIn("A I", spoken)
        self.assertIn("three point one four", spoken)
        self.assertTrue(spoken.endswith("!"))
        self.assertNotIn("!!", spoken)

    def test_terminal_punctuation_added(self):
        self.assertEqual(prepare_for_tts("Nobody survived"),
                         "Nobody survived.")

    def test_split_long_sentence(self):
        sentence = (" ".join(["word"] * 12) + ", "
                    + " ".join(["more"] * 12) + ", "
                    + " ".join(["end"] * 8) + ".")
        chunks = split_long_sentence(sentence, max_words=24)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(split_long_sentence("Short one."), ["Short one."])

    def test_estimate_and_fit_speed_bounds(self):
        est = estimate_speech_seconds(" ".join(["word"] * 155), speed=1.0)
        self.assertAlmostEqual(est, 60.0, places=1)
        self.assertEqual(fit_voice_speed(1.09, 30.0, 36.0), 1.09)
        self.assertEqual(fit_voice_speed(1.09, 72.0, 36.0), 1.28)
        fitted = fit_voice_speed(1.09, 40.0, 36.0)
        self.assertGreater(fitted, 1.09)
        self.assertLessEqual(fitted, 1.28)
        self.assertEqual(fit_voice_speed(1.09, 90.0, None), 1.09)


class AudioMixTests(unittest.TestCase):
    def test_trim_and_compress_silence(self):
        audio = np.concatenate([np.zeros(RATE, np.float32), tone(1.0),
                                np.zeros(RATE, np.float32), tone(1.0),
                                np.zeros(RATE // 2, np.float32)])
        trimmed = trim_silence(audio, RATE)
        self.assertLess(len(trimmed), len(audio) - RATE)
        compressed = compress_silence(trimmed, RATE)
        gaps = silence_gaps(compressed, RATE, min_gap_seconds=0.3)
        self.assertEqual(gaps, [])
        self.assertLess(len(compressed), len(trimmed))

    def test_rms_normalization_consistent_level(self):
        quiet = normalize_speech_rms(tone(1.0, amplitude=0.05))
        loud = normalize_speech_rms(tone(1.0, amplitude=0.8))
        self.assertAlmostEqual(rms_dbfs(quiet), -19.0, delta=0.2)
        self.assertAlmostEqual(rms_dbfs(quiet), rms_dbfs(loud), delta=0.2)
        self.assertLessEqual(float(np.max(np.abs(loud))), 0.89)

    def test_ducking_envelope_depth_and_release(self):
        env = ducking_envelope(4 * RATE, RATE, [(1.0, 2.0)], depth_db=7.0)
        self.assertAlmostEqual(float(env[int(0.5 * RATE)]), 1.0, places=2)
        self.assertAlmostEqual(float(env[int(1.5 * RATE)]),
                               10 ** (-7 / 20), delta=0.02)
        # Still partly ducked shortly after speech (hold + slow release).
        self.assertLess(float(env[int(2.4 * RATE)]), 0.9)
        self.assertAlmostEqual(float(env[int(3.9 * RATE)]), 1.0, places=2)

    def test_soft_cap(self):
        capped = soft_cap(np.array([0.5, -0.5, 0.01], np.float32), 0.12)
        self.assertLessEqual(float(np.max(np.abs(capped))), 0.12)
        self.assertAlmostEqual(float(capped[2]), 0.01, delta=0.002)


class MasteringTests(unittest.TestCase):
    def test_parse_and_build_filter(self):
        log = ('[Parsed_loudnorm_0 @ 0x1]\n{\n"input_i" : "-20.10",\n'
               '"input_tp" : "-3.00",\n"input_lra" : "5.00",\n'
               '"input_thresh" : "-30.10",\n"output_i" : "-14.00",\n'
               '"target_offset" : "0.10"\n}\n')
        measured = parse_loudnorm_measurement(log)
        self.assertEqual(measured["input_i"], -20.10)
        filt = build_linear_filter(measured)
        self.assertIn("linear=true", filt)
        self.assertIn("measured_I=-20.10", filt)
        self.assertIn("aresample=48000", filt)
        self.assertIn("TP=-1.5", single_pass_filter())
        self.assertIsNone(parse_loudnorm_measurement("no json"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_two_pass_lands_on_target(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "in.wav", Path(td) / "out.wav"
            # Quiet speech-like bursts: well under -14 LUFS before mastering.
            audio = np.concatenate(
                [tone(0.8, 0.08, 160), np.zeros(RATE // 4, np.float32)] * 8)
            stereo = np.stack([audio, audio], axis=1)
            with wave.open(str(src), "wb") as handle:
                handle.setnchannels(2)
                handle.setsampwidth(2)
                handle.setframerate(RATE)
                handle.writeframes(
                    (stereo * 32767).astype("<i2").tobytes())
            report = normalize_audio_file(shutil.which("ffmpeg"), src, dst)
            self.assertLess(report["before_lufs"], -16.0)
            self.assertAlmostEqual(report["after_lufs"], -14.0, delta=0.6)
            self.assertLessEqual(report["after_tp"], -1.2)
            with wave.open(str(dst), "rb") as handle:
                self.assertEqual(handle.getframerate(), 48000)


class VoicePlanFitTests(unittest.TestCase):
    def _plan(self, words=60):
        return [{"speech": " ".join(["word"] * words) + ".",
                 "min_duration": 0}]

    def test_max_duration_speeds_up_within_bounds(self):
        import studio_renderer as studio

        class FakeVoice:
            def __init__(self):
                self.speeds = []

            def create(self, text, voice, speed, lang):
                self.speeds.append(speed)
                # 0.4s per word at speed 1.0, inversely proportional to speed
                seconds = len(text.split()) * 0.4 / speed
                return np.full(int(seconds * RATE), 0.1, np.float32), RATE

        voice = FakeVoice()
        with patch.object(studio, "voice_engine", return_value=voice):
            total = studio.voice_plan(self._plan(), "current",
                                      max_duration=20.0, voice_speed=1.09)
        self.assertGreater(max(voice.speeds), 1.09)
        self.assertLessEqual(max(voice.speeds), 1.28)
        self.assertLessEqual(total, 20.5)

    def test_no_cap_keeps_speed(self):
        import studio_renderer as studio

        class FakeVoice:
            def __init__(self):
                self.speeds = []

            def create(self, text, voice, speed, lang):
                self.speeds.append(speed)
                return np.full(RATE, 0.1, np.float32), RATE

        voice = FakeVoice()
        with patch.object(studio, "voice_engine", return_value=voice):
            studio.voice_plan(self._plan(10), "current")
        self.assertEqual(voice.speeds, [1.04])


class AudioQaTests(unittest.TestCase):
    def test_plan_qa_flags_dead_air_and_pace(self):
        audio = np.concatenate([tone(1.0), np.zeros(RATE, np.float32),
                                tone(1.0)])
        plan = [{"speech": " ".join(["word"] * 10), "audio": audio,
                 "voice_start": 0.08, "start": 0.0}]
        report = analyze_plan_audio(plan, RATE)
        self.assertFalse(report["publisher_eligible"])
        self.assertTrue(any("dead air" in w for w in report["warnings"]))

    def test_mix_wav_qa(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "mix.wav"
            audio = tone(1.0, 0.2)
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(RATE)
                handle.writeframes((audio * 32767).astype("<i2").tobytes())
            report = analyze_mix_wav(path)
            self.assertEqual(report["sample_rate"], RATE)
            self.assertLess(report["peak_dbfs"], 0)


if __name__ == "__main__":
    unittest.main()
