"""Opt-in YouTube uploader for a verified ASTRA handoff.

Default mode is dry-run. Requires an existing authorized OAuth token JSON and
Google API Python dependencies for --execute. Never starts uploads implicitly.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


def _write_once(path: Path, payload: dict) -> None:
    """Create an exclusive, durable local record; never overwrite an attempt."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(str(path), flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    directory_fd = os.open(str(path.parent), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _verified_video_snapshot(source: Path, destination: Path, expected_sha256: str) -> None:
    """Copy media into a private immutable-for-this-run snapshot and verify it."""
    digest = hashlib.sha256()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(str(destination), flags, 0o600)
    try:
        with source.open("rb") as incoming, os.fdopen(descriptor, "wb") as outgoing:
            for block in iter(lambda: incoming.read(1024 * 1024), b""):
                digest.update(block)
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
    except Exception:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise
    if digest.hexdigest() != expected_sha256:
        destination.unlink(missing_ok=True)
        raise ValueError("Video changed while creating verified upload snapshot")

try:
    from integrations.meta_verify_handoff import verify
except ModuleNotFoundError:
    from meta_verify_handoff import verify

def upload(handoff: Path, token: Path | None = None, execute: bool = False, privacy: str = "private") -> dict:
    if privacy not in {"private", "unlisted", "public"}:
        raise ValueError("Invalid privacy setting")
    checked = verify(handoff)
    if not checked["verified"]:
        return {"uploaded": False, "ready": False, "error": checked["error"]}
    if not execute:
        return {"uploaded": False, "ready": True, "mode": "dry-run", "video": checked["video"], "title": checked["title"], "privacy": privacy}
    attempt_path = handoff.with_name(handoff.name + ".youtube-upload-attempt.json")
    result_path = handoff.with_name(handoff.name + ".youtube-upload-result.json")
    if (attempt_path.exists() or attempt_path.is_symlink()
            or result_path.exists() or result_path.is_symlink()):
        raise ValueError("YouTube upload attempt already consumed; inspect YouTube Studio before any retry")
    if token is None or not token.is_file():
        raise ValueError("Existing OAuth token JSON required for --execute")
    # Import only on explicit execution: local validation works without packages.
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    credentials = Credentials.from_authorized_user_file(str(token), ["https://www.googleapis.com/auth/youtube.upload"])
    if not credentials.refresh_token and not credentials.valid:
        raise ValueError("OAuth token has no usable access or refresh credentials")
    if not credentials.valid:
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
        else:
            raise ValueError("OAuth token invalid; reauthorization required")
    # Do not upload to an unexpected channel, even with a valid OAuth token.
    expected_channel = os.environ.get("ASTRA_YOUTUBE_CHANNEL_ID")
    if not expected_channel:
        raise ValueError("Set ASTRA_YOUTUBE_CHANNEL_ID before --execute")
    # Recheck the file immediately before starting the upload.
    checked = verify(handoff)
    if not checked["verified"]:
        raise ValueError("Handoff changed before upload")
    service = build("youtube", "v3", credentials=credentials, cache_discovery=False)
    try:
        channels = service.channels().list(part="id", mine=True).execute().get("items", [])
    except Exception as exc:
        raise RuntimeError("Unable to verify OAuth channel identity; upload blocked") from exc
    if not any(item.get("id") == expected_channel for item in channels):
        raise ValueError("OAuth account does not match ASTRA_YOUTUBE_CHANNEL_ID")
    # Upload from a private snapshot, not the mutable source path. The digest
    # is checked while copying and the snapshot remains present through transfer.
    with tempfile.TemporaryDirectory(prefix="astra-youtube-upload-") as snapshot_dir:
        snapshot = Path(snapshot_dir) / "verified-video.mp4"
        _verified_video_snapshot(Path(checked["video"]), snapshot, checked["sha256"])
        request = service.videos().insert(
            part="snippet,status",
            body={"snippet": {"title": checked["title"], "description": checked.get("description", "")},
                  "status": {"privacyStatus": privacy}},
            media_body=MediaFileUpload(str(snapshot), mimetype="video/mp4", resumable=True),
        )
        # Consume the handoff before the first network transfer. If the process or
        # connection fails, a rerun must inspect Studio instead of risking a duplicate.
        _write_once(attempt_path, {
            "schema": "astra.meta.youtube_upload_attempt.v1",
            "handoff": str(handoff.resolve()),
            "video_sha256": checked["sha256"],
            "privacy": privacy,
            "automatic_retry": False,
            "status": "attempt_consumed_before_upload_call",
        })
        response = None
        try:
            while response is None:
                _, response = request.next_chunk()
        except Exception as exc:
            _write_once(result_path, {
                "schema": "astra.meta.youtube_upload_result.v1",
                "status": "upload_outcome_indeterminate_or_failed",
                "automatic_retry": False,
                "error_type": type(exc).__name__,
            })
            raise RuntimeError("YouTube upload outcome is indeterminate; inspect Studio. Automatic retry blocked.") from None
        video_id = response.get("id") if isinstance(response, dict) else None
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            _write_once(result_path, {
                "schema": "astra.meta.youtube_upload_result.v1",
                "status": "upload_response_unverified",
                "automatic_retry": False,
            })
            raise RuntimeError("YouTube response did not contain a valid video ID; inspect Studio before retrying")
        result = {"uploaded": True, "video_id": video_id, "url": f"https://www.youtube.com/watch?v={video_id}", "privacy": privacy, "automatic_retry": False}
        _write_once(result_path, {
            "schema": "astra.meta.youtube_upload_result.v1",
            "status": "upload_response_received",
            "video_id": video_id,
            "url": result["url"],
            "privacy": privacy,
            "automatic_retry": False,
        })
        return result

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--token", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()
    print(json.dumps(upload(args.handoff, args.token, args.execute, args.privacy), indent=2))

if __name__ == "__main__":
    main()
