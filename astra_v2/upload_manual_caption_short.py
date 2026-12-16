"""Upload one manually reviewed caption-only Short and verify public processing."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from astra_v2.youtube import Youtube

CHANNEL_ID = "UCc9fHSuRnqq_C2C0DpLyRRg"
RECEIPT = Path("manual-caption-upload-receipt.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_video(path: Path) -> dict:
    """Inspect MP4 streams with PyAV, avoiding a system ffprobe dependency."""
    import av

    with av.open(str(path)) as container:
        streams = []
        for stream in container.streams:
            if stream.type == "video":
                streams.append({
                    "codec_type": "video",
                    "width": int(stream.width or 0),
                    "height": int(stream.height or 0),
                })
            elif stream.type == "audio":
                streams.append({"codec_type": "audio"})
        duration = float(container.duration or 0) / float(av.time_base)
    return {"streams": streams, "format": {"duration": str(duration)}}


def validate_package(candidate_path: Path, approval_path: Path, artifact_root: Path):
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    review_path = artifact_root / "rayvan-short.review.json"
    captions_path = artifact_root / "rayvan-short.captions.json"
    video_path = artifact_root / "rayvan-short.mp4"
    if not all(path.is_file() for path in (review_path, captions_path, video_path)):
        raise RuntimeError("Caption render artifact is incomplete")
    review = json.loads(review_path.read_text(encoding="utf-8"))
    captions = json.loads(captions_path.read_text(encoding="utf-8"))
    render = review.get("render") or {}
    cid = str(candidate.get("content_id") or "")
    if not cid or approval.get("candidate_id") != cid or review.get("candidate_id") != cid:
        raise RuntimeError("Candidate identity mismatch")
    if approval.get("decision") != "approve_public_upload":
        raise RuntimeError("Explicit public-upload approval is missing")
    if not str(approval.get("reviewer") or "").strip() or len(str(approval.get("review_notes") or "").strip()) < 30:
        raise RuntimeError("Editorial reviewer and substantive review notes are required")
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise RuntimeError("Review-only candidate flag changed: " + flag)
    if approval.get("candidate_sha256") != sha256(candidate_path):
        raise RuntimeError("Candidate hash does not match the reviewed version")
    if approval.get("video_sha256") != sha256(video_path):
        raise RuntimeError("Rendered video hash does not match the reviewed version")
    if approval.get("captions_sha256") != sha256(captions_path):
        raise RuntimeError("Caption sidecar hash does not match the reviewed version")
    checks = {
        "quality": render.get("quality_check") == "passed",
        "resolution": render.get("resolution") == "1080x1920",
        "duration_profile": render.get("duration_profile_within_range") is True,
        "burned_in": render.get("burned_in_captions") is True and captions.get("burned_in") is True,
        "coverage": render.get("caption_coverage_complete") is True and captions.get("caption_coverage_complete") is True,
        "timing_method": captions.get("caption_timing_method") == "character_weighted_estimate_not_forced_alignment",
    }
    if not all(checks.values()):
        raise RuntimeError("Render/caption checks failed: " + ",".join(k for k, v in checks.items() if not v))
    rows = captions.get("captions") or []
    if not rows or len(rows) != int(render.get("caption_count") or 0):
        raise RuntimeError("Caption manifest count mismatch")
    word_counts = [len(str(row.get("caption") or "").split()) for row in rows]
    if any(count < 3 or count > 8 for count in word_counts):
        raise RuntimeError("Caption card outside the readable 3–8 word range")
    speech = [str(scene.get("speech") or "").strip() for scene in candidate.get("performance_scenes", [])]
    if not speech or any(not re.search(r'[.!?]["\')\]]*$', line) for line in speech):
        raise RuntimeError("Every scene must end with a complete punctuated sentence")
    if sum(len(line.split()) for line in speech) != int(captions.get("captioned_words") or -1):
        raise RuntimeError("Caption coverage word count differs from the approved script")
    media = probe_video(video_path)
    streams = media.get("streams") or []
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if len(video_streams) != 1 or len(audio_streams) != 1:
        raise RuntimeError("MP4 must contain exactly one video and one audio stream")
    if (video_streams[0].get("width"), video_streams[0].get("height")) != (1080, 1920):
        raise RuntimeError("MP4 resolution mismatch")
    actual_duration = float((media.get("format") or {}).get("duration") or 0)
    expected_duration = float(captions.get("duration_seconds") or 0)
    if actual_duration <= 0 or abs(actual_duration - expected_duration) > 0.75:
        raise RuntimeError("MP4 and caption timeline durations differ")
    title = str(candidate.get("title") or "").strip()
    if not title or len(title) > 100:
        raise RuntimeError("YouTube title is missing or too long")
    tags = approval.get("tags") or ["captioned storytelling", "original short story", "lighthouse mystery"]
    if not isinstance(tags, list) or not tags or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
        raise RuntimeError("Approved upload tags are invalid")
    return candidate, video_path, title, [tag.strip() for tag in tags[:15]], checks


def main():
    candidate_path = Path(os.environ.get("ASTRA_MANUAL_CAPTION_CANDIDATE", "manual-candidates/lighthouse-belt.json"))
    approval_path = Path(os.environ.get("ASTRA_MANUAL_CAPTION_APPROVAL", "manual-candidates/lighthouse-belt.approval.json"))
    artifact_root = Path(os.environ.get("ASTRA_MANUAL_CAPTION_ARTIFACT_DIR", "manual-render"))
    candidate, video_path, title, tags, checks = validate_package(candidate_path, approval_path, artifact_root)
    channel_cfg = json.loads(Path("channels.json").read_text(encoding="utf-8"))
    channel = (channel_cfg.get("channels") or {}).get("rayvan") or {}
    if not channel.get("publish_enabled") or channel.get("expected_channel_id") != CHANNEL_ID:
        raise RuntimeError("RAYVAN channel lock failed")
    cid = candidate["content_id"]
    premise = str(candidate.get("premise") or "").strip()
    question = str(candidate.get("question") or "").strip()
    description = (
        "An original captioned short story from RAYVAN.\n\n"
        + premise
        + ("\n\n" + question if question else "")
        + f"\n\nASTRA-ID:{cid}\n#Shorts"
    )[:5000]
    receipt = {"candidate_id": cid, "channel": "rayvan", "privacy": "public",
               "status": "not_started", "video_url": None, "checks": checks}
    with Youtube(CHANNEL_ID) as youtube:
        channel_record = youtube.authorize()
        recent_ids, recent_titles = youtube.recent(channel_record)
        if cid in recent_ids or title.casefold() in recent_titles:
            receipt["status"] = "skipped_duplicate"
            RECEIPT.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            print("ASTRA_MANUAL_CAPTION_RESULT=" + json.dumps(receipt), flush=True)
            return
        video_id = youtube.upload(video_path, title, description, synthetic=False,
                                  made_for_kids=False, tags=tags)
        receipt.update({"video_id": video_id, "status": "upload_submitted",
                        "video_url": "https://www.youtube.com/watch?v=" + video_id})
        RECEIPT.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        status = {}
        for _ in range(40):
            status = youtube.status(video_id)
            if status.get("privacyStatus") == "public" and status.get("uploadStatus") == "processed":
                break
            if status.get("uploadStatus") in ("failed", "rejected"):
                receipt["status"] = "youtube_processing_failed"
                receipt["youtube_status"] = status
                RECEIPT.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
                raise RuntimeError("YouTube processing failed; no public/processed confirmation")
            time.sleep(15)
        if status.get("privacyStatus") != "public" or status.get("uploadStatus") != "processed":
            receipt["status"] = "processing_not_confirmed"
            receipt["youtube_status"] = status
            RECEIPT.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            raise RuntimeError("YouTube public/processed readback was not confirmed")
        receipt["status"] = "public_processed"
        receipt["youtube_status"] = status
        RECEIPT.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        print("ASTRA_MANUAL_CAPTION_PUBLIC_PROCESSED=" + json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
