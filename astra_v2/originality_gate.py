"""Rendered-output originality gate: near-duplicate screening vs. known videos.

Purpose
-------
YouTube's inauthentic / reused-content policy is a monetisation risk when a
channel publishes many templated Shorts.  This module fingerprints a
*candidate* rendered video from several decoded frames and compares it with
fingerprints of recent published (or same-batch) videos.  A candidate whose
frames are perceptually near-identical to a reference is flagged/blocked.

This is only a near-duplicate signal against a known reference set.  It does
not prove a video is original, policy-safe, or publishable, and it never
grants publication approval: ``publisher_eligible`` and
``publication_approval`` are always ``False`` in every verdict.

Hash reuse
----------
The 64-bit difference hash is *reused* from
:func:`astra_v2.visual_diversity.stage_signature` (with its
``hamming_distance``); it is not reimplemented here.  That hash crops the
central illustrated stage (x 12-88%, y 30-72%) before computing horizontal
gradients, so captions, sidebars and title furniture do not dominate the
fingerprint.  ``astra/asset_package_qa.py`` and
``astra_v2/story_visual_review_packet.py`` only use exact-pixel SHA-256
identity, which cannot detect a re-encoded near-duplicate, so nothing is
reused from them.

Threshold rationale (defaults, both configurable)
-------------------------------------------------
``DEFAULT_MAX_HAMMING_DISTANCE = 6`` bits out of 64 (~9%):

* ``visual_diversity.suspicious_reuse`` uses 3 for frames rendered by the
  same pipeline.  A *rendered, encoded, then decoded* output can flip a few
  more gradient comparisons through re-encoding, resampling and small
  sampling-time offsets, so 6 tolerates that jitter while staying strict.
* Unrelated frames have an expected Hamming distance of ~32; if hash bits
  were independent, P(distance <= 6) would be ~4.5e-12 per pair.  Real
  gradient bits are correlated (flat/dark scenes collide), which is why a
  single matching frame is not enough:
* ``DEFAULT_MIN_MATCHING_FRAMES = 2`` *distinct* reference frames must match
  distinct candidate frames within the threshold before blocking (capped by
  the frames actually available, so a one-frame candidate/reference can
  still block on its sole match -- the fail-closed direction).

Calibrate both numbers in report-only mode against the real published
corpus before ever enforcing.  Sample comparable story-stage frames (e.g.
beat midpoints, or ~10/30/50/70/90% of duration); avoid title/end cards and
caption-only frames, whose hashes collide across unrelated videos.

Modes and the intended seam (NOT wired into any publish path)
-------------------------------------------------------------
``check_originality(..., report_only=True)`` is the default: it returns a
verdict dict and never raises for near-duplicates or malformed input.
``report_only=False`` is opt-in enforce mode: it raises
:class:`OriginalityBlockedError` (carrying the verdict) when blocked.

Intended call site, to be added separately after calibration and explicit
approval -- this module deliberately does not wire itself in, so existing
approval semantics are unchanged:

1. After rendering and decoded-frame extraction/QA, *before* any
   publish/upload approval is consumed, call ``check_originality`` with the
   candidate frames and the stored reference set; persist the verdict with
   the candidate for audit.
2. Run report-only first.  Only later, if approved, pass
   ``report_only=False`` at that seam and treat ``OriginalityBlockedError``
   as a pre-publish block.  A "pass" still requires every existing human /
   quota / copyright approval; it is never publisher eligibility.
3. Append a fingerprint to the reference set only after publication is
   verified elsewhere (or label it as a same-batch fingerprint when
   screening a batch against itself).  Keep the set to recent videos.

Fail-closed rules: near-duplicate => blocked; malformed candidate,
reference, or configuration => blocked; an *empty* reference set is the one
exception -- it passes but is flagged ``no_reference`` because there was
nothing to compare against (it is not evidence of originality).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path

from PIL import Image

from astra_v2.visual_diversity import hamming_distance, stage_signature

SCHEMA_VERSION = 1
ALGORITHM = "dhash64_stage_crop_v1"
HASH_BITS = 64
FINGERPRINT_KIND = "astra_rendered_frame_fingerprint"
REFERENCE_SET_KIND = "astra_originality_reference_set"
VERDICT_KIND = "astra_originality_gate_verdict"

DEFAULT_MAX_HAMMING_DISTANCE = 6
DEFAULT_MIN_MATCHING_FRAMES = 2

MAX_FRAMES_PER_FINGERPRINT = 128
MAX_REFERENCES = 5000
_MAX_ID_CHARS = 200


class OriginalityBlockedError(ValueError):
    """Raised only in enforce mode when the gate blocks a candidate."""

    def __init__(self, verdict):
        self.verdict = verdict
        reasons = ",".join(verdict.get("reasons") or ["blocked"])
        super().__init__(f"originality_gate_blocked:{reasons}")


# --------------------------------------------------------------------------
# Fingerprint construction / normalisation
# --------------------------------------------------------------------------

def _clean_id(value, field):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"invalid_{field}")
    value = value.strip()
    if len(value) > _MAX_ID_CHARS:
        raise ValueError(f"invalid_{field}")
    return value


def _parse_hash(value):
    """Parse a precomputed 64-bit hash: int, 16 hex chars, or 0x-prefixed."""
    if isinstance(value, bool):
        raise ValueError("invalid_dhash")
    if isinstance(value, int):
        if 0 <= value < (1 << HASH_BITS):
            return value
        raise ValueError("dhash_out_of_range")
    if isinstance(value, str):
        text = value.strip().lower()
        if text.startswith("0x"):
            text = text[2:]
        if len(text) == 16 and all(c in "0123456789abcdef" for c in text):
            return int(text, 16)
    raise ValueError("invalid_dhash")


def _is_hash_string(value):
    if not isinstance(value, str):
        return False
    text = value.strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    return len(text) == 16 and all(c in "0123456789abcdef" for c in text)


def _format_hash(value):
    return format(value, "016x")


def _validate_timestamps(timestamps, count):
    if timestamps is None:
        return [None] * count
    if isinstance(timestamps, (str, bytes)) or not isinstance(
            timestamps, (list, tuple)):
        raise ValueError("invalid_timestamps")
    if len(timestamps) != count:
        raise ValueError("timestamps_length_mismatch")
    cleaned = []
    for value in timestamps:
        if value is None:
            cleaned.append(None)
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("invalid_timestamp")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError("invalid_timestamp")
        cleaned.append(value)
    present = [t for t in cleaned if t is not None]
    if any(b <= a for a, b in zip(present, present[1:])):
        raise ValueError("timestamps_not_increasing")
    return cleaned


def _canonical_fingerprint(hashes, timestamps, content_id, label):
    if not hashes:
        raise ValueError("fingerprint_has_no_frames")
    if len(hashes) > MAX_FRAMES_PER_FINGERPRINT:
        raise ValueError("too_many_frames")
    stamps = _validate_timestamps(timestamps, len(hashes))
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": FINGERPRINT_KIND,
        "algorithm": ALGORITHM,
        "hash_bits": HASH_BITS,
        "content_id": _clean_id(content_id, "content_id"),
        "label": _clean_id(label, "label"),
        "frames": [
            {
                "index": index,
                "timestamp_seconds": stamps[index],
                "dhash": _format_hash(value),
            }
            for index, value in enumerate(hashes)
        ],
    }


def _hash_from_frame_item(item, index):
    """Return (hash_int, timestamp_or_None) for one frame input."""
    if isinstance(item, dict):
        stamp = item.get("timestamp_seconds")
        if "dhash" in item or "hash" in item:
            return _parse_hash(item.get("dhash", item.get("hash"))), stamp
        if "path" in item:
            item = item["path"]
            if not isinstance(item, (str, Path)):
                raise ValueError(f"invalid_frame_path:{index}")
            return _hash_from_frame_item(item, index)[0], stamp
        raise ValueError(f"invalid_frame_entry:{index}")
    if isinstance(item, bool):
        raise ValueError(f"invalid_frame_entry:{index}")
    if isinstance(item, int):
        return _parse_hash(item), None
    if isinstance(item, Image.Image):
        try:
            return stage_signature(item), None
        except Exception as exc:  # too small / unreadable pixels
            raise ValueError(f"invalid_frame_image:{index}:{exc}") from exc
    if isinstance(item, (str, Path)):
        if isinstance(item, str) and _is_hash_string(item):
            return _parse_hash(item), None
        path = Path(item)
        if not path.is_file():
            raise ValueError(f"frame_file_missing:{index}:{path}")
        try:
            with Image.open(path) as opened:
                opened.load()
                return stage_signature(opened), None
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"invalid_frame_image:{index}:{exc}") from exc
    raise ValueError(f"invalid_frame_entry:{index}")


def fingerprint_frames(frames, *, content_id=None, timestamps=None,
                       label=None):
    """Fingerprint rendered frames into a JSON-serialisable dict.

    ``frames`` is a non-empty list/tuple whose items may each be a PIL
    image, a frame image path (str/Path), a precomputed hash (int or
    16-hex string), or a dict ``{"dhash": ..., "timestamp_seconds": ...}``
    / ``{"path": ..., "timestamp_seconds": ...}``.  ``timestamps`` is an
    optional parallel list of sampling times in seconds (strictly
    increasing).  Raises ``ValueError`` on malformed input; use
    :func:`check_originality` for the fail-closed, non-raising verdict.
    """
    if isinstance(frames, (str, bytes, dict)) or not isinstance(
            frames, (list, tuple)):
        raise ValueError("frames_must_be_a_list")
    if not frames:
        raise ValueError("frames_empty")
    hashes, stamps = [], []
    for index, item in enumerate(frames):
        value, stamp = _hash_from_frame_item(item, index)
        hashes.append(value)
        stamps.append(stamp)
    if timestamps is not None:
        stamps = timestamps
    elif all(stamp is None for stamp in stamps):
        stamps = None
    return _canonical_fingerprint(hashes, stamps, content_id, label)


def fingerprint_from_hashes(hashes, *, content_id=None, timestamps=None,
                            label=None):
    """Build a fingerprint from precomputed hashes (ints / hex strings)."""
    if isinstance(hashes, (str, bytes, dict)) or not isinstance(
            hashes, (list, tuple)):
        raise ValueError("hashes_must_be_a_list")
    return fingerprint_frames(list(hashes), content_id=content_id,
                              timestamps=timestamps, label=label)


def normalize_fingerprint(obj):
    """Validate a fingerprint dict and return its canonical form.

    Accepts the canonical ``frames`` form, a ``hashes``/``dhashes`` list, or
    a single ``dhash``.  A mismatched ``algorithm``/``hash_bits``/
    ``schema_version`` is malformed: hashes from another algorithm must
    never be compared against these.
    """
    if not isinstance(obj, dict):
        raise ValueError("fingerprint_must_be_an_object")
    if obj.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ValueError("unsupported_fingerprint_schema_version")
    if obj.get("algorithm", ALGORITHM) != ALGORITHM:
        raise ValueError("fingerprint_algorithm_mismatch")
    if obj.get("hash_bits", HASH_BITS) != HASH_BITS:
        raise ValueError("fingerprint_hash_bits_mismatch")
    if obj.get("kind", FINGERPRINT_KIND) not in (FINGERPRINT_KIND,):
        raise ValueError("fingerprint_kind_mismatch")
    content_id = obj.get("content_id", obj.get("id"))
    label = obj.get("label")
    if "frames" in obj:
        frames = obj["frames"]
        if not isinstance(frames, list) or not frames:
            raise ValueError("fingerprint_has_no_frames")
        hashes, stamps = [], []
        for index, entry in enumerate(frames):
            # A stored fingerprint carries hashes only; never resolve
            # image paths out of reference/candidate JSON.
            if isinstance(entry, dict):
                if "index" in entry and entry["index"] != index:
                    raise ValueError("fingerprint_frame_index_mismatch")
                if "dhash" not in entry and "hash" not in entry:
                    raise ValueError("fingerprint_frame_missing_dhash")
            elif isinstance(entry, str) and not _is_hash_string(entry):
                raise ValueError("invalid_dhash")
            value, stamp = _hash_from_frame_item(entry, index)
            hashes.append(value)
            stamps.append(stamp)
        if all(stamp is None for stamp in stamps):
            stamps = None
        return _canonical_fingerprint(hashes, stamps, content_id, label)
    for key in ("hashes", "dhashes"):
        if key in obj:
            values = obj[key]
            if not isinstance(values, list) or not values:
                raise ValueError("fingerprint_has_no_frames")
            return fingerprint_from_hashes(
                values, content_id=content_id,
                timestamps=obj.get("timestamps"), label=label)
    if "dhash" in obj:
        return fingerprint_from_hashes(
            [obj["dhash"]], content_id=content_id, label=label)
    raise ValueError("fingerprint_has_no_frames")


def normalize_reference_set(obj):
    """Validate a reference set into a list of canonical fingerprints.

    Accepts ``None``/``[]`` (empty), a reference-set dict
    (``{"fingerprints": [...]}``), a single fingerprint dict, or a list of
    fingerprint dicts.  Any malformed entry invalidates the whole set
    (fail closed) rather than being silently dropped.
    """
    if obj is None:
        return []
    if isinstance(obj, dict):
        for key in ("fingerprints", "references", "items"):
            if key in obj:
                if obj.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
                    raise ValueError("unsupported_reference_schema_version")
                if obj.get("kind", REFERENCE_SET_KIND) != REFERENCE_SET_KIND:
                    raise ValueError("reference_set_kind_mismatch")
                if obj.get("algorithm", ALGORITHM) != ALGORITHM:
                    raise ValueError("reference_set_algorithm_mismatch")
                entries = obj[key]
                break
        else:
            entries = [obj]  # a single fingerprint
    elif isinstance(obj, (list, tuple)):
        entries = list(obj)
    else:
        raise ValueError("reference_set_malformed")
    if not isinstance(entries, list):
        raise ValueError("reference_set_malformed")
    if len(entries) > MAX_REFERENCES:
        raise ValueError("reference_set_too_large")
    return [normalize_fingerprint(entry) for entry in entries]


def reference_set_payload(fingerprints):
    """Canonical JSON-serialisable reference-set document."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": REFERENCE_SET_KIND,
        "algorithm": ALGORITHM,
        "hash_bits": HASH_BITS,
        "fingerprints": normalize_reference_set(fingerprints),
    }


# --------------------------------------------------------------------------
# Persistence helpers
# --------------------------------------------------------------------------

def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return payload


def _read_json(path, what):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"{what}_missing:{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{what}_malformed:{exc}") from exc


def save_reference_set(path, fingerprints):
    """Validate and atomically write a reference set; returns the payload."""
    return _atomic_write_json(path, reference_set_payload(fingerprints))


def load_reference_set(path):
    """Load a reference set file into canonical fingerprints.

    Raises ``ValueError`` if the file is missing or malformed -- callers
    screening a candidate must treat that as fail-closed, never as an
    empty (passing) reference set.  The CLI does exactly that.
    """
    return normalize_reference_set(_read_json(path, "reference_set"))


def save_fingerprint(path, fingerprint):
    return _atomic_write_json(path, normalize_fingerprint(fingerprint))


def load_fingerprint(path):
    return normalize_fingerprint(_read_json(path, "fingerprint"))


# --------------------------------------------------------------------------
# Comparison / gate
# --------------------------------------------------------------------------

def _hashes_of(fingerprint):
    return [int(frame["dhash"], 16) for frame in fingerprint["frames"]]


def _validate_config(max_hamming_distance, min_matching_frames):
    if isinstance(max_hamming_distance, bool) or not isinstance(
            max_hamming_distance, int) or not 0 <= max_hamming_distance <= HASH_BITS:
        raise ValueError("invalid_max_hamming_distance")
    if isinstance(min_matching_frames, bool) or not isinstance(
            min_matching_frames, int) or not 1 <= min_matching_frames <= MAX_FRAMES_PER_FINGERPRINT:
        raise ValueError("invalid_min_matching_frames")


def compare_fingerprints(candidate, reference, *,
                         max_hamming_distance=DEFAULT_MAX_HAMMING_DISTANCE,
                         min_matching_frames=DEFAULT_MIN_MATCHING_FRAMES):
    """Compare two fingerprints; returns a JSON-serialisable match detail.

    Matching is a maximum bipartite matching between candidate and
    reference frames (distinct frames on both sides), preferring the
    smallest distances, so one reused still cannot count twice.
    """
    _validate_config(max_hamming_distance, min_matching_frames)
    cand = normalize_fingerprint(candidate)
    ref = normalize_fingerprint(reference)
    cand_hashes, ref_hashes = _hashes_of(cand), _hashes_of(ref)
    distances = [[hamming_distance(c, r) for r in ref_hashes]
                 for c in cand_hashes]
    # Adjacency per candidate frame, closest reference frames first.
    adjacency = [
        sorted((j for j in range(len(ref_hashes))
                if distances[i][j] <= max_hamming_distance),
               key=lambda j: distances[i][j])
        for i in range(len(cand_hashes))
    ]
    matched_ref = {}  # reference index -> candidate index

    def augment(i, seen):
        for j in adjacency[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in matched_ref or augment(matched_ref[j], seen):
                matched_ref[j] = i
                return True
        return False

    for i in range(len(cand_hashes)):
        augment(i, set())
    frame_matches = [
        {
            "candidate_index": i,
            "reference_index": j,
            "candidate_timestamp_seconds":
                cand["frames"][i]["timestamp_seconds"],
            "reference_timestamp_seconds":
                ref["frames"][j]["timestamp_seconds"],
            "hamming_distance": distances[i][j],
        }
        for j, i in sorted(matched_ref.items(), key=lambda kv: kv[1])
    ]
    required = min(min_matching_frames, len(cand_hashes), len(ref_hashes))
    closest = min(min(row) for row in distances)
    return {
        "reference_content_id": ref["content_id"],
        "reference_label": ref["label"],
        "candidate_frame_count": len(cand_hashes),
        "reference_frame_count": len(ref_hashes),
        "matched_frames": len(frame_matches),
        "required_matches": required,
        "near_duplicate": len(frame_matches) >= required,
        "closest_hamming_distance": closest,
        "frame_matches": frame_matches,
    }


def _base_verdict(report_only, max_hamming_distance, min_matching_frames):
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": VERDICT_KIND,
        "mode": "report_only" if report_only else "enforce",
        "report_only": bool(report_only),
        # This gate can only block or clear the originality check; it
        # never makes anything eligible to publish.
        "publisher_eligible": False,
        "publication_approval": False,
        "algorithm": ALGORITHM,
        "threshold": {
            "max_hamming_distance": max_hamming_distance,
            "min_matching_frames": min_matching_frames,
            "hash_bits": HASH_BITS,
        },
        "candidate_fingerprint": None,
        "reference_set_count": 0,
        "reference_count": 0,
        "excluded_self_count": 0,
        "matches": [],
        "closest_reference": None,
        "flags": [],
        "reasons": [],
        "error": None,
    }


def _finish_verdict(verdict, blocked, report_only):
    verdict["blocked"] = bool(blocked)
    verdict["passed"] = not blocked
    verdict["status"] = "blocked" if blocked else "pass"
    if blocked and not report_only:
        raise OriginalityBlockedError(verdict)
    return verdict


def _malformed_verdict(message, report_only, max_hamming_distance,
                       min_matching_frames, candidate_fingerprint=None):
    verdict = _base_verdict(report_only, max_hamming_distance,
                            min_matching_frames)
    verdict["candidate_fingerprint"] = candidate_fingerprint
    verdict["flags"] = ["malformed_input"]
    verdict["reasons"] = ["malformed_input"]
    verdict["error"] = {"code": "malformed_input", "message": str(message)}
    return _finish_verdict(verdict, True, report_only)


def _candidate_fingerprint(candidate, content_id, timestamps, label):
    if isinstance(candidate, dict):
        fingerprint = normalize_fingerprint(candidate)
        if content_id is not None or timestamps is not None or label is not None:
            hashes = _hashes_of(fingerprint)
            stamps = timestamps if timestamps is not None else [
                frame["timestamp_seconds"] for frame in fingerprint["frames"]]
            if all(stamp is None for stamp in stamps):
                stamps = None
            fingerprint = _canonical_fingerprint(
                hashes, stamps,
                content_id if content_id is not None
                else fingerprint["content_id"],
                label if label is not None else fingerprint["label"])
        return fingerprint
    return fingerprint_frames(candidate, content_id=content_id,
                              timestamps=timestamps, label=label)


def check_originality(candidate, references=None, *, report_only=True,
                      max_hamming_distance=DEFAULT_MAX_HAMMING_DISTANCE,
                      min_matching_frames=DEFAULT_MIN_MATCHING_FRAMES,
                      content_id=None, timestamps=None, label=None,
                      exclude_same_content_id=True):
    """Screen a candidate against reference fingerprints.

    ``candidate`` is a fingerprint dict or a frames list as accepted by
    :func:`fingerprint_frames` (PIL images, paths, or precomputed hashes).
    ``references`` is anything :func:`normalize_reference_set` accepts
    (``None``/``[]`` = empty).  A reference whose ``content_id`` equals the
    candidate's is excluded as a self-reference (flagged), so re-checking
    an already-published video does not block itself; batch duplicates
    have distinct ids and are still caught.

    Report-only (default) never raises for malformed input or a
    near-duplicate; it returns the verdict.  Enforce mode
    (``report_only=False``) raises :class:`OriginalityBlockedError` when
    blocked.  Empty references pass with a ``no_reference`` flag in both
    modes.  ``publisher_eligible`` is always ``False``.
    """
    if not isinstance(report_only, bool):
        return _malformed_verdict(
            "invalid_report_only", True, max_hamming_distance,
            min_matching_frames)
    try:
        _validate_config(max_hamming_distance, min_matching_frames)
        if not isinstance(exclude_same_content_id, bool):
            raise ValueError("invalid_exclude_same_content_id")
        fingerprint = _candidate_fingerprint(
            candidate, content_id, timestamps, label)
        reference_list = normalize_reference_set(references)
    except Exception as exc:  # fail closed on any malformed input
        return _malformed_verdict(
            exc, report_only, max_hamming_distance, min_matching_frames)

    verdict = _base_verdict(report_only, max_hamming_distance,
                            min_matching_frames)
    verdict["candidate_fingerprint"] = fingerprint
    verdict["reference_set_count"] = len(reference_list)
    hashes = _hashes_of(fingerprint)
    if all(value in (0, (1 << HASH_BITS) - 1) for value in hashes):
        # Flat/solid stage frames hash degenerately and collide easily;
        # surface that instead of treating the fingerprint as strong.
        verdict["flags"].append("low_information_hashes")

    compared = []
    for reference in reference_list:
        if (exclude_same_content_id
                and fingerprint["content_id"] is not None
                and reference["content_id"] == fingerprint["content_id"]):
            verdict["excluded_self_count"] += 1
            continue
        compared.append(reference)
    if verdict["excluded_self_count"]:
        verdict["flags"].append("self_reference_excluded")
    verdict["reference_count"] = len(compared)

    if not compared:
        verdict["flags"].append("no_reference")
        verdict["reasons"] = ["no_reference"]
        return _finish_verdict(verdict, False, report_only)

    comparisons = [
        compare_fingerprints(
            fingerprint, reference,
            max_hamming_distance=max_hamming_distance,
            min_matching_frames=min_matching_frames)
        for reference in compared
    ]
    comparisons.sort(key=lambda c: (not c["near_duplicate"],
                                    -c["matched_frames"],
                                    c["closest_hamming_distance"]))
    verdict["matches"] = [c for c in comparisons if c["matched_frames"]]
    closest = min(comparisons, key=lambda c: c["closest_hamming_distance"])
    verdict["closest_reference"] = {
        "reference_content_id": closest["reference_content_id"],
        "closest_hamming_distance": closest["closest_hamming_distance"],
        "matched_frames": closest["matched_frames"],
        "required_matches": closest["required_matches"],
    }
    blocked = any(c["near_duplicate"] for c in comparisons)
    if blocked:
        verdict["reasons"] = ["near_duplicate_reference"]
    elif verdict["matches"]:
        verdict["flags"].append("partial_frame_match")
        verdict["reasons"] = ["clear_of_reference_set"]
    else:
        verdict["reasons"] = ["clear_of_reference_set"]
    return _finish_verdict(verdict, blocked, report_only)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _add_frame_args(parser):
    parser.add_argument("--frames", nargs="+", required=True,
                        help="decoded frame image paths, in sampling order")
    parser.add_argument("--timestamps", nargs="*", type=float, default=None,
                        help="optional sampling time (seconds) per frame")
    parser.add_argument("--content-id", default=None)
    parser.add_argument("--label", default=None)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m astra_v2.originality_gate",
        description="Near-duplicate originality screening for rendered "
                    "frames. Report-only by default; never publishes.")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="screen frames vs. a reference set")
    _add_frame_args(check)
    check.add_argument("--reference", default=None,
                       help="reference-set JSON (see save_reference_set); "
                            "omitted means an empty, no_reference set")
    check.add_argument("--enforce", action="store_true",
                       help="exit 1 when blocked (default: report-only, "
                            "always exit 0)")
    check.add_argument("--max-hamming-distance", type=int,
                       default=DEFAULT_MAX_HAMMING_DISTANCE)
    check.add_argument("--min-matching-frames", type=int,
                       default=DEFAULT_MIN_MATCHING_FRAMES)
    finger = sub.add_parser("fingerprint",
                            help="print a fingerprint for frame images")
    _add_frame_args(finger)
    finger.add_argument("--output", default=None,
                        help="also write the fingerprint JSON to this path")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "fingerprint":
        try:
            fingerprint = fingerprint_frames(
                args.frames, content_id=args.content_id,
                timestamps=args.timestamps, label=args.label)
            if args.output:
                save_fingerprint(args.output, fingerprint)
        except Exception as exc:
            print(json.dumps({"status": "blocked",
                              "reasons": ["malformed_input"],
                              "publisher_eligible": False,
                              "error": {"code": "malformed_input",
                                        "message": str(exc)}},
                             indent=2, sort_keys=True))
            return 2
        print(json.dumps(fingerprint, indent=2, sort_keys=True))
        return 0

    report_only = not args.enforce
    references = []
    reference_error = None
    if args.reference is not None:
        try:
            references = load_reference_set(args.reference)
        except Exception as exc:  # an intended reference set that cannot
            reference_error = exc  # be read must fail closed, not pass
    if reference_error is not None:
        try:
            fingerprint = fingerprint_frames(
                args.frames, content_id=args.content_id,
                timestamps=args.timestamps, label=args.label)
        except Exception:
            fingerprint = None
        try:
            verdict = _malformed_verdict(
                reference_error, report_only, args.max_hamming_distance,
                args.min_matching_frames, candidate_fingerprint=fingerprint)
        except OriginalityBlockedError as exc:
            verdict = exc.verdict
    else:
        try:
            verdict = check_originality(
                args.frames, references, report_only=report_only,
                max_hamming_distance=args.max_hamming_distance,
                min_matching_frames=args.min_matching_frames,
                content_id=args.content_id, timestamps=args.timestamps,
                label=args.label)
        except OriginalityBlockedError as exc:
            verdict = exc.verdict
    print(json.dumps(verdict, indent=2, sort_keys=True))
    # Exit code reflects a block only in enforce mode.
    return 1 if (args.enforce and verdict["blocked"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
