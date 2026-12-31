"""Caption-lane ASR QA wiring: manifest timing vs recognized word timing.

Phase 2 added :func:`astra_v2.caption_timing_qa.compare_caption_timing`
(manifest rows vs ASR word timings -> per-caption drift), but nothing fed
it: the caption lane's timing is a character-weighted estimate and was
never checked against the narration audio it ships with. This module is
that wiring, kept deliberately optional and local-only:

* :class:`WordTimestampAdapter` is the protocol any word-timestamp ASR
  backend implements (dict rows or objects with ``word``/``start``/``end``).
* :class:`FasterWhisperWordTimestampAdapter` is the faster-whisper
  implementation. The package is imported lazily, only when transcription
  is actually requested, and the model is loaded with
  ``local_files_only=True`` by default, so importing or running this
  module never downloads a model. faster-whisper is already pinned in the
  main ``requirements.txt`` but is *not* in ``requirements-caption-only.txt``
  (the caption lane's install set); see ``requirements-asr-qa.txt`` for the
  optional, same-pin install used to enable this QA.
* :func:`run_caption_asr_qa` is the entry point. It never raises for ASR
  or manifest problems and never grants approval: the report is
  report-only (``blocking`` is False, ``publisher_eligible`` is False),
  matching the Phase 2 drift checker's semantics, but fail-closed in its
  claim -- ``pass`` is True only when ASR actually ran and every caption
  was within the drift threshold. When ASR is not enabled, not installed,
  or its model is not already cached locally, the status is
  ``"unavailable"`` with a machine-readable ``reason`` and ``pass`` False,
  rather than a silent skip that looks like a pass.

The caption renderer calls :func:`run_caption_lane_asr_qa`, which is a
cheap no-op report unless ``ASTRA_CAPTION_ASR_QA=1`` is set, so existing
renders pay no import, model-load, or CPU cost until an operator opts in.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
from typing import Mapping, Protocol, runtime_checkable

from astra_v2.caption_timing_qa import (
    DEFAULT_DRIFT_THRESHOLD_SECONDS, compare_caption_timing,
)
from astra_v2.subtitle_export import normalize_caption_rows

ASR_QA_ENV_VAR = "ASTRA_CAPTION_ASR_QA"
DEFAULT_MODEL_SIZE = "tiny.en"


class AsrUnavailable(RuntimeError):
    """ASR cannot run here; ``reason`` is a stable machine-readable code."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@runtime_checkable
class WordTimestampAdapter(Protocol):
    """A word-timestamp ASR backend.

    ``transcribe_words`` returns one row per recognized word, either a
    mapping ``{"word", "start", "end"}`` or an object with those
    attributes (e.g. ``faster_whisper_adapter.WordTiming``), times in
    seconds from the start of the audio. Implementations raise
    :class:`AsrUnavailable` when the backend or its model is not usable
    locally; other exceptions are treated as ASR errors by the caller.
    """

    name: str

    def transcribe_words(self, audio_path):  # -> Sequence[Mapping | object]
        ...


def _word_row(row) -> dict:
    if isinstance(row, Mapping):
        return {"word": row.get("word"), "start": row.get("start"),
                "end": row.get("end")}
    return {"word": getattr(row, "word", None),
            "start": getattr(row, "start", None),
            "end": getattr(row, "end", None)}


class FasterWhisperWordTimestampAdapter:
    """faster-whisper backend, guarded by an optional lazy import.

    ``local_files_only`` defaults to True: a model that is not already in
    the local Hugging Face cache makes ASR ``unavailable`` instead of
    triggering a download. Pass ``local_files_only=False`` only as an
    explicit operator decision to fetch the (free, local) model once.
    """

    name = "faster-whisper"

    def __init__(self, model_size: str = DEFAULT_MODEL_SIZE,
                 compute_type: str = "int8", device: str = "cpu",
                 local_files_only: bool = True, language: str = "en"):
        self.model_size = model_size
        self.compute_type = compute_type
        self.device = device
        self.local_files_only = bool(local_files_only)
        self.language = language
        self._model = None

    @staticmethod
    def package_available() -> bool:
        try:
            return importlib.util.find_spec("faster_whisper") is not None
        except (ImportError, ValueError):
            return False

    def _load_model(self):
        if self._model is not None:
            return self._model
        if not self.package_available():
            raise AsrUnavailable("faster_whisper_not_installed")
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:  # broken/partial install
            raise AsrUnavailable(
                f"faster_whisper_import_failed:{type(exc).__name__}") from exc
        try:
            self._model = WhisperModel(
                self.model_size, device=self.device,
                compute_type=self.compute_type,
                local_files_only=self.local_files_only)
        except TypeError as exc:
            # A build without local_files_only could download implicitly;
            # refuse rather than risk a surprise fetch.
            raise AsrUnavailable(
                "faster_whisper_local_files_only_unsupported") from exc
        except Exception as exc:
            # Most commonly: model not in the local cache and downloads
            # are disabled. That is "unavailable", not a caption failure.
            raise AsrUnavailable(
                f"faster_whisper_model_unavailable:{type(exc).__name__}"
            ) from exc
        return self._model

    def transcribe_words(self, audio_path) -> list[dict]:
        path = Path(audio_path)
        if not path.is_file():
            raise AsrUnavailable("audio_missing")
        model = self._load_model()
        # vad_filter stays off: VAD trimming can drop/shift edge words,
        # which would corrupt the drift comparison against a manifest
        # that covers the full narration.
        segments, _info = model.transcribe(
            str(path), language=self.language, beam_size=1,
            word_timestamps=True, vad_filter=False)
        words = []
        for segment in segments:
            for item in getattr(segment, "words", None) or []:
                text = str(getattr(item, "word", "") or "").strip()
                if text:
                    words.append({"word": text,
                                  "start": float(item.start),
                                  "end": float(item.end)})
        return words


def _base_report(engine: str) -> dict:
    return {
        "schema_version": 1,
        "status": "unavailable",
        "available": False,
        "pass": False,
        "report_only": True,
        "blocking": False,
        "publisher_eligible": False,
        "engine": engine,
        "reason": None,
        "failures": [],
        "drift": None,
    }


def run_caption_asr_qa(audio_path, manifest, adapter=None,
                       drift_threshold_seconds: float =
                       DEFAULT_DRIFT_THRESHOLD_SECONDS) -> dict:
    """Run the manifest-vs-ASR drift check; report-only, fail-closed.

    ``manifest`` is caption rows or a sidecar dict with ``captions`` (the
    shapes the caption lane already produces). ``adapter`` defaults to
    :class:`FasterWhisperWordTimestampAdapter`. Status is ``"pass"``,
    ``"fail"`` (drift/mismatch/invalid inputs), or ``"unavailable"``
    (ASR could not run); only ``"pass"`` sets ``pass`` True.
    """
    adapter = adapter if adapter is not None \
        else FasterWhisperWordTimestampAdapter()
    report = _base_report(str(getattr(adapter, "name", "asr")))
    try:
        captions = normalize_caption_rows(manifest)
    except (ValueError, TypeError) as exc:
        report["status"] = "fail"
        report["failures"] = [f"manifest_invalid:{exc}"]
        return report
    if not Path(audio_path).is_file():
        report["reason"] = "audio_missing"
        report["failures"] = ["asr_unavailable:audio_missing"]
        return report
    try:
        raw_words = adapter.transcribe_words(audio_path)
        word_timings = [_word_row(row) for row in raw_words]
    except AsrUnavailable as exc:
        report["reason"] = exc.reason
        report["failures"] = [f"asr_unavailable:{exc.reason}"]
        return report
    except Exception as exc:  # ASR crash is not evidence about captions
        report["reason"] = f"asr_error:{type(exc).__name__}"
        report["failures"] = [f"asr_unavailable:{report['reason']}"]
        return report
    report["available"] = True
    try:
        drift = compare_caption_timing(
            captions, word_timings,
            drift_threshold_seconds=drift_threshold_seconds)
    except (ValueError, TypeError) as exc:
        report["status"] = "fail"
        report["failures"] = [f"word_timings_invalid:{exc}"]
        return report
    drift["publisher_eligible"] = False
    report["drift"] = drift
    report["failures"] = list(drift["failures"])
    report["pass"] = bool(drift["pass"])
    report["status"] = "pass" if report["pass"] else "fail"
    return report


def caption_asr_qa_enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(ASR_QA_ENV_VAR, "")).strip().lower() in {
        "1", "true", "yes", "on"}


def run_caption_lane_asr_qa(audio_path, manifest, adapter=None, env=None,
                            drift_threshold_seconds: float =
                            DEFAULT_DRIFT_THRESHOLD_SECONDS) -> dict:
    """Caption-lane hook: cheap ``unavailable`` report unless opted in.

    An explicitly passed ``adapter`` is itself the opt-in (tests and
    operator tools); otherwise ``ASTRA_CAPTION_ASR_QA=1`` must be set
    before any ASR import, model load, or transcription happens.
    """
    if adapter is None and not caption_asr_qa_enabled(env):
        report = _base_report(FasterWhisperWordTimestampAdapter.name)
        report["reason"] = "asr_qa_not_enabled"
        report["failures"] = ["asr_unavailable:asr_qa_not_enabled"]
        return report
    return run_caption_asr_qa(
        audio_path, manifest, adapter=adapter,
        drift_threshold_seconds=drift_threshold_seconds)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", required=True,
                        help="Narration audio (WAV/MP4) the captions cover")
    parser.add_argument("--manifest", required=True,
                        help="Caption manifest JSON (rows or sidecar dict)")
    parser.add_argument("--model", default=DEFAULT_MODEL_SIZE)
    parser.add_argument("--drift-threshold-seconds", type=float,
                        default=DEFAULT_DRIFT_THRESHOLD_SECONDS)
    parser.add_argument(
        "--allow-model-download", action="store_true",
        help="Explicitly allow fetching the free faster-whisper model "
             "into the local cache if it is not already present")
    args = parser.parse_args(argv)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    adapter = FasterWhisperWordTimestampAdapter(
        model_size=args.model,
        local_files_only=not args.allow_model_download)
    report = run_caption_asr_qa(
        args.audio, manifest, adapter=adapter,
        drift_threshold_seconds=args.drift_threshold_seconds)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
