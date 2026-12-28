"""Local read-only YouTube observer for caption-lane preflight.

Requires a human operator to confirm the channel's current daily upload limit
and absence of in-flight resumable sessions in YouTube Studio. The Data API
does not expose either value as a reliable channel-level field. The observer
never uploads, writes queue state, or dispatches workflows.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import unicodedata

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_platform_preflight import SCHEMA, MIN_SPACING_MINUTES, _read_json
from astra_v2.caption_lane_serial_handoff import validate_just_in_time_candidate

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
MAX_HISTORY_PAGES = 200
MAX_DAILY_UPLOADS = 100


def _normalize_title(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    # Preserve Unicode letters and digits; ASCII-only filtering collapses many
    # non-Latin titles to the same empty key and creates false duplicate blocks.
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())


def _private_key(private_path, public_path):
    private_file = Path(private_path)
    public_file = Path(public_path)
    if (private_file.is_symlink() or not private_file.is_file()
            or not 0 < private_file.stat().st_size <= 16384):
        raise ValueError("observer_private_key_missing_or_invalid")
    if os.name == "posix" and stat.S_IMODE(private_file.stat().st_mode) & 0o077:
        raise ValueError("observer_private_key_permissions_not_private")
    private = serialization.load_pem_private_key(
        private_file.read_bytes(), password=None)
    trusted = base64.b64decode(public_file.read_text(encoding="ascii").strip(), validate=True)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("observer_key_must_be_ed25519")
    derived = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if len(trusted) != 32 or trusted != derived:
        raise ValueError("observer_private_key_not_trusted")
    return private


def _api_get(client, endpoint, token, params):
    response = client.get(
        API + "/" + endpoint, params=params,
        headers={"Authorization": "Bearer " + token},
    )
    if response.status_code >= 400:
        raise ValueError("youtube_read_only_api_error:" + endpoint + ":" + str(response.status_code))
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("youtube_api_response_invalid:" + endpoint)
    return payload


def observe_and_sign_caption_lane_platform_preflight(
    *, bundle_dir, output_path, expected_channel_id, observer_id,
    daily_limit, studio_daily_limit_confirmed,
    no_pending_resumable_sessions_confirmed,
    client_id, client_secret, refresh_token,
    observer_private_key_path, observer_public_key_path,
    serial_journal_path=None, serial_candidate_path=None,
    now=None, client_factory=httpx.Client,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("observer_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", str(expected_channel_id or "")):
        raise ValueError("expected_youtube_channel_id_invalid")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", str(observer_id or "")):
        raise ValueError("observer_identity_invalid")
    if type(daily_limit) is not int or not 1 <= daily_limit <= MAX_DAILY_UPLOADS:
        raise ValueError("operator_daily_limit_invalid")
    if studio_daily_limit_confirmed is not True:
        raise ValueError("youtube_studio_daily_limit_confirmation_required")
    if no_pending_resumable_sessions_confirmed is not True:
        raise ValueError("no_pending_resumable_sessions_confirmation_required")
    if not all(isinstance(v, str) and v.strip() for v in (client_id, client_secret, refresh_token)):
        raise ValueError("youtube_read_only_oauth_credentials_missing")

    root = Path(bundle_dir).resolve()
    output = Path(output_path)
    if output.resolve() != (root / "platform-preflight.json").resolve():
        raise ValueError("platform_receipt_output_must_be_bundle_platform_preflight")
    if output.is_symlink() or output.exists():
        raise ValueError("platform_receipt_output_already_exists")
    preview, preview_raw = _read_json(root / "caption-lane-queue-preview.json", "caption_lane_preview")
    fresh, fresh_raw = _read_json(root / "caption-lane-fresh-preflight.json", "caption_lane_fresh_preflight")
    record_preview = preview.get("queue_record_preview")
    evidence = preview.get("evidence")
    candidate_id = preview.get("candidate_id")
    title = record_preview.get("title") if isinstance(record_preview, dict) else None
    if (not isinstance(candidate_id, str) or not candidate_id
            or not isinstance(title, str) or not title.strip()
            or fresh.get("candidate_id") != candidate_id):
        raise ValueError("caption_lane_candidate_or_title_invalid")
    if preview.get("schema") != "astra.caption.lane_queue_preview.v1":
        raise ValueError("caption_lane_preview_schema_invalid")
    if fresh.get("schema") != "astra.caption.lane_fresh_preflight.v1":
        raise ValueError("caption_lane_fresh_preflight_schema_invalid")
    if not isinstance(evidence, dict):
        raise ValueError("caption_lane_preview_evidence_missing")
    if (serial_journal_path is None) != (serial_candidate_path is None):
        raise ValueError("serial_jit_journal_and_candidate_must_be_supplied_together")
    serial_jit_digest = None
    if serial_journal_path is not None:
        try:
            journal = json.loads(Path(serial_journal_path).read_text(encoding="utf-8"))
            candidate = json.loads(Path(serial_candidate_path).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("serial_jit_input_invalid") from exc
        gate = validate_just_in_time_candidate(journal, fresh, candidate, now=now)
        if gate.get("candidate_id") != candidate_id:
            raise ValueError("serial_jit_observer_candidate_mismatch")
        serial_jit_digest = hashlib.sha256(_canonical(gate)).hexdigest()
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"): 
        if not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get(field) or "")):
            raise ValueError("caption_lane_preview_digest_invalid:" + field)

    private = _private_key(observer_private_key_path, observer_public_key_path)
    with client_factory(timeout=30) as client:
        token_response = client.post(TOKEN_URL, data={
            "client_id": client_id, "client_secret": client_secret,
            "refresh_token": refresh_token, "grant_type": "refresh_token",
        })
        if token_response.status_code >= 400:
            raise ValueError("youtube_read_only_oauth_refresh_failed")
        token = token_response.json().get("access_token")
        if not isinstance(token, str) or not token:
            raise ValueError("youtube_read_only_access_token_missing")
        token_info = client.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": token})
        if token_info.status_code >= 400:
            raise ValueError("youtube_oauth_scope_verification_failed")
        scopes = set(str(token_info.json().get("scope") or "").split())
        youtube_scopes = {scope for scope in scopes if "youtube" in scope.casefold()}
        if youtube_scopes != {"https://www.googleapis.com/auth/youtube.readonly"}:
            raise ValueError("youtube_oauth_must_be_read_only_scope_only")

        channel_data = _api_get(client, "channels", token, {
            "part": "contentDetails", "mine": "true", "maxResults": 2,
        })
        channels = channel_data.get("items")
        if not isinstance(channels, list) or len(channels) != 1:
            raise ValueError("youtube_authenticated_channel_not_unique")
        channel = channels[0]
        if channel.get("id") != expected_channel_id:
            raise ValueError("youtube_authenticated_channel_mismatch")
        uploads_playlist = (((channel.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads"))
        if not isinstance(uploads_playlist, str) or not uploads_playlist:
            raise ValueError("youtube_uploads_playlist_unavailable")

        video_ids, page_token, pages = [], None, 0
        while True:
            params = {"part": "snippet,contentDetails", "playlistId": uploads_playlist, "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            page = _api_get(client, "playlistItems", token, params)
            items = page.get("items")
            if not isinstance(items, list):
                raise ValueError("youtube_upload_history_invalid")
            for item in items:
                video_id = (((item.get("contentDetails") or {}).get("videoId"))
                            or (((item.get("snippet") or {}).get("resourceId") or {}).get("videoId")))
                if not isinstance(video_id, str) or not video_id:
                    raise ValueError("youtube_upload_history_contains_unidentifiable_item")
                video_ids.append(video_id)
            pages += 1
            page_token = page.get("nextPageToken")
            if not page_token:
                break
            if pages >= MAX_HISTORY_PAGES:
                raise ValueError("youtube_upload_history_page_cap_reached_incomplete")
        if len(video_ids) != len(set(video_ids)):
            raise ValueError("youtube_upload_history_duplicate_video_ids")
        videos = []
        for offset in range(0, len(video_ids), 50):
            batch = video_ids[offset:offset + 50]
            data = _api_get(client, "videos", token, {
                "part": "snippet,status,processingDetails",
                "id": ",".join(batch), "maxResults": 50,
            })
            batch_items = data.get("items")
            if not isinstance(batch_items, list) or len(batch_items) != len(batch):
                raise ValueError("youtube_upload_history_video_details_incomplete")
            videos.extend(batch_items)

    target_title = _normalize_title(title)
    duplicate_ids, duplicate_titles = [], []
    public_today, last_public = 0, None
    rolling_day_start = now - timedelta(hours=24)
    pending_visible = 0
    for video in videos:
        snippet = video.get("snippet") or {}
        status = video.get("status") or {}
        processing = video.get("processingDetails") or {}
        video_id = video.get("id")
        description = str(snippet.get("description") or "")
        if re.search(r"(?m)^ASTRA-ID:" + re.escape(candidate_id) + r"\s*$", description):
            duplicate_ids.append(video_id)
        if _normalize_title(snippet.get("title")) == target_title:
            duplicate_titles.append(video_id)
        if (status.get("uploadStatus") == "uploaded"
                or processing.get("processingStatus") == "processing"):
            pending_visible += 1
        if status.get("privacyStatus") == "public":
            published = snippet.get("publishedAt")
            if not isinstance(published, str):
                raise ValueError("youtube_public_upload_timestamp_missing")
            try:
                published_at = datetime.fromisoformat(published.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("youtube_public_upload_timestamp_invalid") from exc
            if published_at.tzinfo is None:
                raise ValueError("youtube_public_upload_timestamp_timezone_missing")
            published_at = published_at.astimezone(timezone.utc)
            if published_at >= rolling_day_start:
                public_today += 1
            if last_public is None or published_at > last_public:
                last_public = published_at

    if duplicate_ids or duplicate_titles:
        raise ValueError("youtube_live_duplicate_detected")
    if pending_visible:
        raise ValueError("youtube_visible_upload_processing_pending")
    if public_today >= daily_limit:
        raise ValueError("operator_daily_publication_cap_reached")
    if last_public and now - last_public < timedelta(minutes=MIN_SPACING_MINUTES):
        raise ValueError("youtube_minimum_publication_spacing_blocked")

    checked = now
    expires = now + timedelta(seconds=55)
    record = {
        "schema": SCHEMA,
        "decision": "platform_preflight_clear",
        "observer_id": observer_id,
        "channel_id": expected_channel_id,
        "candidate_id": candidate_id,
        "preview_sha256": hashlib.sha256(preview_raw).hexdigest(),
        "fresh_preflight_sha256": hashlib.sha256(fresh_raw).hexdigest(),
        **({"serial_jit_gate_sha256": serial_jit_digest} if serial_jit_digest else {}),
        "candidate_sha256": evidence["candidate_sha256"],
        "video_sha256": evidence["video_sha256"],
        "captions_sha256": evidence["captions_sha256"],
        "checked_at": checked.isoformat(),
        "expires_at": expires.isoformat(),
        "history_complete": True,
        "matched_content_hashes": [],
        "matched_title_keys": [],
        "daily_limit": daily_limit,
        "uploads_today": public_today,
        "pending_uploads": 0,
        "minimum_spacing_minutes": MIN_SPACING_MINUTES,
        "last_public_upload_at": last_public.isoformat() if last_public else None,
        "daily_limit_source": "operator_confirmed_youtube_studio",
        "pending_uploads_scope": "youtube_api_visible_processing_resources_plus_operator_session_check",
    }
    document = {
        "record": record,
        "signature_ed25519": base64.b64encode(private.sign(_canonical(record))).decode("ascii"),
    }
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(document, sort_keys=True, indent=2) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_lane_platform_preflight_signed_read_only",
        "candidate_id": candidate_id,
        "history_complete": True,
        "public_uploads_today": public_today,
        "operator_daily_limit": daily_limit,
        "pending_api_visible_uploads": pending_visible,
        "operator_confirmed_no_resumable_sessions": True,
        "serial_jit_gate_bound": serial_jit_digest is not None,
        "expires_at": expires.isoformat(),
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    parser.add_argument("--observer-id", required=True)
    parser.add_argument("--daily-limit", required=True, type=int,
                        help="operator-confirmed YouTube Studio daily limit; not exposed by Data API")
    parser.add_argument("--confirm-studio-daily-limit", action="store_true")
    parser.add_argument("--confirm-no-pending-resumable-sessions", action="store_true")
    parser.add_argument("--observer-private-key", required=True)
    parser.add_argument("--observer-public-key", required=True)
    parser.add_argument("--serial-journal")
    parser.add_argument("--serial-candidate")
    args = parser.parse_args(argv)
    result = observe_and_sign_caption_lane_platform_preflight(
        bundle_dir=args.bundle, output_path=args.output,
        expected_channel_id=args.expected_channel_id, observer_id=args.observer_id,
        daily_limit=args.daily_limit,
        studio_daily_limit_confirmed=args.confirm_studio_daily_limit,
        no_pending_resumable_sessions_confirmed=args.confirm_no_pending_resumable_sessions,
        client_id=os.environ.get("YOUTUBE_CLIENT_ID"),
        client_secret=os.environ.get("YOUTUBE_CLIENT_SECRET"),
        refresh_token=os.environ.get("YOUTUBE_REFRESH_TOKEN"),
        observer_private_key_path=args.observer_private_key,
        observer_public_key_path=args.observer_public_key,
        serial_journal_path=args.serial_journal,
        serial_candidate_path=args.serial_candidate,
    )
    print("ASTRA_CAPTION_LANE_PLATFORM_OBSERVER=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
