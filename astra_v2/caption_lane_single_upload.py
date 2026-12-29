"""One-attempt, channel-locked caption-only YouTube publisher.

Dry-run is the default. Live execution requires both --execute and the
ASTRA_CAPTION_LANE_EXECUTE=1 environment switch. A one-time attempt marker is
created immediately before the upload call; uncertain transfers are never
retried automatically. This path does not touch the Studio fiction publisher.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import math
import time

from astra_v2.caption_lane_publish_authorization import (
    verify_caption_lane_publish_authorization,
)
from astra_v2.caption_lane_attempt_ledger import verify_reserved_attempt
from astra_v2.youtube import Youtube

CHANNEL_ID_PATTERN = re.compile(r"UC[A-Za-z0-9_-]{22}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_video_duration(path: str | Path) -> float:
    """Read the encoded MP4 duration and enforce the global Shorts ceiling."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            check=True, capture_output=True, text=True, timeout=20,
        )
        duration = float(json.loads(result.stdout)["format"]["duration"])
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError,
            json.JSONDecodeError) as exc:
        raise ValueError("caption_lane_video_duration_probe_failed") from exc
    if not math.isfinite(duration) or duration <= 0 or duration > 60:
        raise ValueError("caption_lane_video_duration_must_be_at_most_60_seconds")
    return duration


def _write_once(path: Path, value: dict) -> None:
    if path.is_symlink():
        raise ValueError("caption_lane_publish_report_must_not_be_symlink")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        # The attempt marker is the durable duplicate barrier. Persist its
        # directory entry before the upload request can leave this process.
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_descriptor = os.open(path.parent, directory_flags)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def publish_caption_lane_once(
    *, bundle_dir, authorization_path, publish_public_key,
    queue_authorization_path, release_public_key, independent_public_key,
    editorial_public_key, qa_registry_path, qa_public_key,
    production_public_key, platform_receipt_path, platform_public_key,
    expected_channel_id, execute=False, require_serial_jit_gate=False, now=None, youtube_factory=Youtube,
    processing_poll_attempts=20, processing_poll_interval_seconds=15,
    attempt_ledger_path=None,
):
    now = now or datetime.now(timezone.utc)
    if (type(processing_poll_attempts) is not int or not 1 <= processing_poll_attempts <= 40
            or type(processing_poll_interval_seconds) is not int
            or not 1 <= processing_poll_interval_seconds <= 60):
        raise ValueError("caption_lane_processing_poll_bounds_invalid")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("caption_lane_publish_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    if not isinstance(expected_channel_id, str) or not CHANNEL_ID_PATTERN.fullmatch(expected_channel_id):
        raise ValueError("expected_youtube_channel_id_invalid")

    root = Path(bundle_dir).resolve()
    authorization = verify_caption_lane_publish_authorization(
        bundle_dir=root, authorization_path=authorization_path,
        publish_public_key=publish_public_key,
        queue_authorization_path=queue_authorization_path,
        release_public_key=release_public_key,
        independent_public_key=independent_public_key,
        editorial_public_key=editorial_public_key,
        qa_registry_path=qa_registry_path, qa_public_key=qa_public_key,
        production_public_key=production_public_key,
        platform_receipt_path=platform_receipt_path,
        platform_public_key=platform_public_key,
        expected_channel_id=expected_channel_id, require_serial_jit_gate=require_serial_jit_gate, now=now,
    )
    if authorization.get("status") != "caption_lane_single_upload_authorization_verified":
        raise ValueError("single_upload_authorization_not_verified")
    if authorization.get("one_public_upload_authorized") is not True:
        raise ValueError("single_public_upload_not_authorized")
    if (authorization.get("scene_coverage_complete") is not True
            or type(authorization.get("scene_count")) is not int
            or authorization.get("scene_count") < 1):
        raise ValueError("single_upload_scene_coverage_not_verified")
    if authorization.get("automatic_retry_authorized") is not False:
        raise ValueError("automatic_retry_must_remain_disabled")

    # Verify every signed authorization and safety invariant before checking
    # the explicit live-execution switch. No write or upload occurs here.
    if execute and os.getenv("ASTRA_CAPTION_LANE_EXECUTE") != "1":
        raise ValueError("live_caption_lane_execution_switch_not_enabled")
    if authorization.get("channel_id") != expected_channel_id:
        raise ValueError("single_upload_channel_mismatch")
    if type(authorization.get("made_for_kids")) is not bool:
        raise ValueError("caption_lane_publish_audience_classification_required")

    preview_path = root / "caption-lane-queue-write-preview.json"
    if preview_path.is_symlink() or not preview_path.is_file():
        raise ValueError("caption_lane_queue_write_preview_missing")
    preview = json.loads(preview_path.read_text(encoding="utf-8"))
    record = preview.get("queue_record")
    evidence = preview.get("evidence")
    if not isinstance(record, dict) or not isinstance(evidence, dict):
        raise ValueError("caption_lane_queue_record_or_evidence_missing")
    if record.get("genre") != "nonfiction" or record.get("format") != "short" or record.get("renderer") != "caption_only":
        raise ValueError("caption_lane_queue_record_type_invalid")
    candidate_id = str(preview.get("candidate_id") or "")
    title = str(record.get("title") or "").strip()
    description = str(record.get("description") or "").strip()
    if not candidate_id or not title or len(title) > 100 or not description or len(description) > 4900:
        raise ValueError("caption_lane_upload_metadata_invalid")
    if any(preview.get(k) is not False for k in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_lane_preview_promoted_unexpectedly")
    if authorization.get("candidate_id") != candidate_id:
        raise ValueError("caption_lane_candidate_id_mismatch")

    candidate_path = root / "candidate.json"
    video_path = root / "rayvan-short.mp4"
    captions_path = root / "rayvan-short.captions.json"
    for path, label in ((candidate_path, "candidate"), (video_path, "video"),
                        (captions_path, "captions")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError("caption_lane_" + label + "_file_missing_or_invalid")
    actual = {
        "candidate_sha256": _sha256(candidate_path),
        "video_sha256": _sha256(video_path),
        "captions_sha256": _sha256(captions_path),
    }
    for field, digest in actual.items():
        if digest != evidence.get(field):
            raise ValueError("caption_lane_upload_file_digest_mismatch:" + field)
    # Enforce the platform-wide Shorts limit against the actual encoded file,
    # independently of legacy candidate profile metadata or signed receipts.
    probe_video_duration(video_path)
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    if candidate.get("content_id") != candidate_id:
        raise ValueError("caption_lane_source_candidate_identity_mismatch")
    if candidate.get("approved") is not False or candidate.get("production_ready") is not False or candidate.get("published") is not False:
        raise ValueError("caption_lane_source_candidate_promotion_invalid")

    description_lines = description.splitlines()
    identity_lines = [line.strip() for line in description_lines if line.strip().startswith(("ASTRA-ID:", "ASTRA-V2-ID:"))]
    if identity_lines and identity_lines != ["ASTRA-ID: " + candidate_id]:
        raise ValueError("caption_lane_description_identity_mismatch")
    if not identity_lines:
        description = description.rstrip() + "\n\nASTRA-ID: " + candidate_id

    if not execute:
        return {
            "status": "dry_run_ready_no_upload",
            "candidate_id": candidate_id,
            "channel_id": expected_channel_id,
            "title": title,
            "video_sha256": actual["video_sha256"],
            "authorization_expires_at": authorization["expires_at"],
            "upload_called": False,
            "published": False,
        }

    if not attempt_ledger_path:
        raise ValueError("caption_lane_durable_attempt_ledger_required")
    verify_reserved_attempt(
        ledger_path=attempt_ledger_path,
        authorization=authorization,
        candidate=candidate,
        video_path=video_path,
        expected_channel_id=expected_channel_id,
    )

    attempt_id = authorization["attempt_id"]
    attempt_marker = root / "caption-lane-upload-attempt.json"
    result_path = root / "caption-lane-upload-result.json"
    if attempt_marker.exists() or attempt_marker.is_symlink() or result_path.exists() or result_path.is_symlink():
        raise ValueError("caption_lane_upload_attempt_already_consumed")

    # Authenticate and verify the exact channel before consuming the one-time
    # attempt. Read-only recent-upload checks add a last defensive duplicate gate.
    with youtube_factory(expected_channel_id) as youtube:
        channel = youtube.authorize()
        if not channel or channel.get("id") != expected_channel_id:
            raise ValueError("caption_lane_youtube_channel_identity_mismatch")
        identities, titles = youtube.recent(channel)
        if candidate_id in identities or title.casefold().strip() in titles:
            raise ValueError("caption_lane_recent_duplicate_detected")

        # Re-verify the short-lived platform evidence and single-use approval
        # after OAuth/channel/history checks, immediately before consuming the
        # one-shot attempt marker and calling YouTube's upload endpoint.
        final_authorization = verify_caption_lane_publish_authorization(
            bundle_dir=root, authorization_path=authorization_path,
            publish_public_key=publish_public_key,
            queue_authorization_path=queue_authorization_path,
            release_public_key=release_public_key,
            independent_public_key=independent_public_key,
            editorial_public_key=editorial_public_key,
            qa_registry_path=qa_registry_path, qa_public_key=qa_public_key,
            production_public_key=production_public_key,
            platform_receipt_path=platform_receipt_path,
            platform_public_key=platform_public_key,
            expected_channel_id=expected_channel_id,
            require_serial_jit_gate=require_serial_jit_gate,
            now=datetime.now(timezone.utc),
        )
        if (final_authorization.get("attempt_id") != attempt_id
                or final_authorization.get("one_public_upload_authorized") is not True
                or final_authorization.get("channel_id") != expected_channel_id
                or final_authorization.get("made_for_kids") is not authorization.get("made_for_kids")):
            raise ValueError("caption_lane_final_upload_authorization_changed")
        for field, path in (
            ("candidate_sha256", candidate_path),
            ("video_sha256", video_path),
            ("captions_sha256", captions_path),
        ):
            if _sha256(path) != evidence.get(field):
                raise ValueError("caption_lane_file_changed_before_upload:" + field)

        _write_once(attempt_marker, {
            "schema": "astra.caption.lane_upload_attempt.v1",
            "attempt_id": attempt_id,
            "candidate_id": candidate_id,
            "channel_id": expected_channel_id,
            "video_sha256": actual["video_sha256"],
            "started_at": datetime.now(timezone.utc).isoformat(),
            "automatic_retry": False,
            "status": "attempt_consumed_before_upload_call",
        })
        try:
            video_id = youtube.upload(
                video_path, title, description, synthetic=True,
                made_for_kids=authorization["made_for_kids"])
        except Exception:
            failure = {
                "schema": "astra.caption.lane_upload_result.v1",
                "attempt_id": attempt_id, "candidate_id": candidate_id,
                "channel_id": expected_channel_id,
                "status": "upload_outcome_indeterminate_or_failed",
                "automatic_retry": False, "published": False,
                "note": "Check YouTube Studio before any further action; this attempt is consumed.",
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            _write_once(result_path, failure)
            raise RuntimeError("Caption upload failed or is indeterminate; inspect YouTube Studio. Automatic retry blocked.") from None

        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,}", video_id):
            result = {
                "schema": "astra.caption.lane_upload_result.v1",
                "attempt_id": attempt_id, "candidate_id": candidate_id,
                "channel_id": expected_channel_id, "status": "upload_response_unverified",
                "automatic_retry": False, "published": False,
                "note": "YouTube may have accepted the upload; inspect Studio before any retry.",
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            _write_once(result_path, result)
            return result
        status = {}
        status_check_error = None
        try:
            for poll_index in range(processing_poll_attempts):
                status = youtube.status(video_id)
                upload_status = status.get("uploadStatus") if isinstance(status, dict) else None
                if upload_status != "uploaded" or poll_index + 1 >= processing_poll_attempts:
                    break
                time.sleep(processing_poll_interval_seconds)
        except Exception as exc:
            # The upload ID is already known. Preserve it for manual readback;
            # never turn a status-check failure into another upload attempt.
            status_check_error = type(exc).__name__
            status = {}
        privacy = status.get("privacyStatus") if isinstance(status, dict) else None
        upload_status = status.get("uploadStatus") if isinstance(status, dict) else None
        published = privacy == "public" and upload_status == "processed"
        result = {
            "schema": "astra.caption.lane_upload_result.v1",
            "attempt_id": attempt_id, "candidate_id": candidate_id,
            "channel_id": expected_channel_id, "video_id": video_id,
            "title": title,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "status": ("public_upload_confirmed" if published else
                       "upload_status_check_indeterminate" if status_check_error else
                       "upload_created_public_status_unconfirmed"),
            "privacy_status": privacy, "upload_status": upload_status,
            "status_check_error": status_check_error,
            "automatic_retry": False, "published": published,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        _write_once(result_path, result)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--publish-public-key", required=True)
    parser.add_argument("--queue-authorization", required=True)
    parser.add_argument("--release-public-key", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    parser.add_argument("--platform-receipt", required=True)
    parser.add_argument("--platform-public-key", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    parser.add_argument("--require-serial-jit-gate", action="store_true")
    parser.add_argument("--attempt-ledger")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    key = lambda path: Path(path).read_text(encoding="ascii").strip()
    result = publish_caption_lane_once(
        bundle_dir=args.bundle, authorization_path=args.authorization,
        publish_public_key=key(args.publish_public_key),
        queue_authorization_path=args.queue_authorization,
        release_public_key=key(args.release_public_key),
        independent_public_key=key(args.independent_public_key),
        editorial_public_key=key(args.editorial_public_key),
        qa_registry_path=args.qa_registry, qa_public_key=key(args.qa_public_key),
        production_public_key=key(args.production_public_key),
        platform_receipt_path=args.platform_receipt,
        platform_public_key=key(args.platform_public_key),
        expected_channel_id=args.expected_channel_id, execute=args.execute,
        require_serial_jit_gate=args.require_serial_jit_gate,
        attempt_ledger_path=args.attempt_ledger,
    )
    print("ASTRA_CAPTION_LANE_PUBLISH=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
