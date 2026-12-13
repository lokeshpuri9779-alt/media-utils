"""Fresh, read-only admission check before any caption-lane queue integration.

Consumes a newly fetched durable publisher-state snapshot and an offline signed
release authorization. It creates a one-time report only; it never writes the
publisher queue/state, changes candidate flags, or publishes.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re

from astra_v2.caption_admission_preflight import evaluate_caption_admission
from astra_v2.caption_lane_release_authorization import verify_caption_lane_release_authorization

MAX_SNAPSHOT_AGE = timedelta(minutes=5)
STATE_BRANCH = "astra-state"


def _read_json(path, label, max_bytes=8 *  1024 * 1024):
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > max_bytes:
        raise ValueError(label + "_missing_or_invalid")
    try:
        raw = p.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(data, dict):
        raise ValueError(label + "_invalid")
    return data, raw


def _aware(value, label):
    if not isinstance(value, str):
        raise ValueError(label + "_invalid")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError) as exc:
        raise ValueError(label + "_invalid") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(label + "_timezone_required")
    return result.astimezone(timezone.utc)


def build_caption_lane_fresh_preflight(
    *, bundle_dir, authorization_path, release_public_key,
    independent_public_key, editorial_public_key, qa_registry_path,
    qa_public_key, production_public_key, durable_state_path,
    snapshot_fetched_at, snapshot_commit, now=None, output_path=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("fresh_preflight_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    fetched_at = _aware(snapshot_fetched_at, "durable_snapshot_fetched_at")
    if fetched_at > now + timedelta(minutes=1):
        raise ValueError("durable_snapshot_fetch_time_from_future")
    if now - fetched_at > MAX_SNAPSHOT_AGE:
        raise ValueError("durable_snapshot_stale")
    if not isinstance(snapshot_commit, str) or not re.fullmatch(r"[0-9a-f]{40}", snapshot_commit):
        raise ValueError("durable_snapshot_commit_invalid")

    root = Path(bundle_dir).resolve()
    authorization = verify_caption_lane_release_authorization(
        bundle_dir=root,
        authorization_path=authorization_path,
        release_public_key=release_public_key,
        independent_public_key=independent_public_key,
        editorial_public_key=editorial_public_key,
        qa_registry_path=qa_registry_path,
        qa_public_key=qa_public_key,
        production_public_key=production_public_key,
        now=now,
    )
    projection, projection_raw = _read_json(
        root / "publisher-candidate-projection.json", "caption_projection")
    candidate = projection.get("publisher_candidate_projection")
    if not isinstance(candidate, dict) or candidate.get("content_id") != authorization.get("candidate_id"):
        raise ValueError("fresh_preflight_candidate_binding_mismatch")
    state, state_raw = _read_json(durable_state_path, "fresh_durable_publisher_state")
    admission = evaluate_caption_admission(candidate=candidate, durable_state=state, now=now)
    if admission.get("admission_preflight") != "pass":
        raise ValueError("fresh_caption_admission_blocked:" + str(admission.get("reason")))

    report = {
        "schema": "astra.caption.lane_fresh_preflight.v1",
        "candidate_id": authorization["candidate_id"],
        "authorization_verified": True,
        "authorization_expires_at": authorization["expires_at"],
        "snapshot": {
            "source_branch": STATE_BRANCH,
            "source_commit": snapshot_commit,
            "fetched_at": fetched_at.isoformat(),
            "age_seconds": int((now - fetched_at).total_seconds()),
            "sha256": hashlib.sha256(state_raw).hexdigest(),
        },
        "projection_sha256": hashlib.sha256(projection_raw).hexdigest(),
        "admission": admission,
        "fresh_duplicate_history_checked": True,
        "fresh_internal_daily_quota_and_spacing_checked": True,
        "external_platform_quota_checked": False,
        "external_platform_duplicate_check_required": True,
        "publisher_eligibility_granted": False,
        "queue_written": False,
        "published": False,
        "next_action": "separate_queue_writer_requires_explicit_release_and_platform_api_preflight",
    }
    output = Path(output_path) if output_path else root / "caption-lane-fresh-preflight.json"
    if output.resolve() != (root / "caption-lane-fresh-preflight.json").resolve():
        raise ValueError("fresh_preflight_output_must_stay_inside_bundle")
    if output.is_symlink():
        raise ValueError("fresh_preflight_output_must_not_be_symlink")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(report, sort_keys=True, indent=2) + "\\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_lane_fresh_preflight_passed_read_only",
        "candidate_id": authorization["candidate_id"],
        "fresh_internal_preflight": "pass",
        "external_platform_quota_checked": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--release-public-key", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    parser.add_argument("--durable-state-snapshot", required=True)
    parser.add_argument("--snapshot-fetched-at", required=True)
    parser.add_argument("--snapshot-commit", required=True)
    args = parser.parse_args(argv)
    read_key = lambda p: Path(p).read_text(encoding="ascii").strip()
    result = build_caption_lane_fresh_preflight(
        bundle_dir=args.bundle, authorization_path=args.authorization,
        release_public_key=read_key(args.release_public_key),
        independent_public_key=read_key(args.independent_public_key),
        editorial_public_key=read_key(args.editorial_public_key),
        qa_registry_path=args.qa_registry, qa_public_key=read_key(args.qa_public_key),
        production_public_key=read_key(args.production_public_key),
        durable_state_path=args.durable_state_snapshot,
        snapshot_fetched_at=args.snapshot_fetched_at,
        snapshot_commit=args.snapshot_commit,
    )
    print("ASTRA_CAPTION_LANE_FRESH_PREFLIGHT=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
