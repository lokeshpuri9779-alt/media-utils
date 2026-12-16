"""One-off, user-authorized intake for the eight captioned ASTRA Run #11 Shorts.

The source batch's editorial approval flags are intentionally not rewritten.
This intake honors the user's explicit request to publish these exact rendered
videos, while enforcing render/caption integrity, channel lock, duplicate
checks, public visibility, and YouTube processing readback.
"""
import json
import os
import sys
import time
from pathlib import Path

from astra_v2.youtube import Youtube

RUN_ID = "49782565549"
EXPECTED_BATCH = {
    "rayvan-revision-394ee9c0911645dfebab",
    "rayvan-revision-c9c310e493b7f08a8775",
    "rayvan-revision-2e6f7cdfe1d4bffa5462",
    "rayvan-revision-17d9d472678acafe9e9d",
    "rayvan-revision-17244bc67802de15c2c0",
    "rayvan-revision-4f0bfdb18821fcb6e014",
    "rayvan-revision-a21cc7b5fa0baa3fa523",
    "rayvan-revision-410d1f49c28f8b418195",
}
CHANNEL_ID = "UCc9fHSuRnqq_C2C0DpLyRRg"
MIN_GAP_SECONDS = 300


def load_batch(root: Path):
    found = {}
    for candidate_path in root.rglob("candidate.json"):
        folder = candidate_path.parent
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
        cid = str(candidate.get("content_id", ""))
        if cid not in EXPECTED_BATCH:
            continue
        review_path = folder / "rayvan-short.review.json"
        captions_path = folder / "rayvan-short.captions.json"
        video_path = folder / "rayvan-short.mp4"
        if not all(p.is_file() for p in (review_path, captions_path, video_path)):
            raise RuntimeError(f"Run #11 package incomplete for {cid}")
        review = json.loads(review_path.read_text(encoding="utf-8"))
        captions = json.loads(captions_path.read_text(encoding="utf-8"))
        render = review.get("render") or {}
        checks = {
            "quality_check": render.get("quality_check") == "passed",
            "burned_in_captions": render.get("burned_in_captions") is True and captions.get("burned_in") is True,
            "caption_coverage": render.get("caption_coverage_complete") is True and captions.get("caption_coverage_complete") is True,
            "resolution": render.get("resolution") == "1080x1920",
            "duration": bool(render.get("duration_profile_within_range")) and bool(captions.get("duration_profile_within_range")),
            "caption_count": int(render.get("caption_count") or 0) > 0 and int(captions.get("captioned_words") or 0) > 0,
        }
        failed = [k for k, v in checks.items() if not v]
        if failed:
            raise RuntimeError(f"Render/caption QA failed for {cid}: {','.join(failed)}")
        if cid in found:
            raise RuntimeError(f"Duplicate content ID in artifact: {cid}")
        found[cid] = (candidate, video_path, checks)
    missing = EXPECTED_BATCH - set(found)
    if missing:
        raise RuntimeError("Run #11 artifact missing expected IDs: " + ",".join(sorted(missing)))
    return found


def main():
    root = Path(os.environ.get("ASTRA_RUN11_ARTIFACT_DIR", "run11-artifact"))
    batch = load_batch(root)
    channel_cfg = json.loads(Path("channels.json").read_text(encoding="utf-8"))
    channel = (channel_cfg.get("channels") or {}).get("rayvan") or {}
    if not channel.get("publish_enabled") or channel.get("expected_channel_id") != CHANNEL_ID:
        raise RuntimeError("RAYVAN channel lock failed")
    receipt = {"run_id": RUN_ID, "channel": "rayvan", "privacy": "public", "videos": []}
    with Youtube(CHANNEL_ID) as youtube:
        youtube.authorize()
        recent_ids, recent_titles = youtube.recent({"contentDetails": {"relatedPlaylists": {"uploads": youtube.authorize().get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")}}})
        # Do not rely on playlist state alone for videos uploaded earlier in this run.
        uploaded_this_run = set()
        last_upload_at = None
        for cid in sorted(EXPECTED_BATCH):
            candidate, video_path, checks = batch[cid]
            title = str(candidate["title"]).strip()[:100]
            if cid in recent_ids or title.casefold() in recent_titles:
                receipt["videos"].append({"content_id": cid, "title": title, "status": "skipped_duplicate"})
                print("ASTRA_RUN11_SKIP_DUPLICATE=" + cid, flush=True)
                continue
            if last_upload_at is not None:
                wait = MIN_GAP_SECONDS - (time.monotonic() - last_upload_at)
                if wait > 0:
                    print(f"ASTRA_RUN11_INTERVAL_WAIT_SECONDS={int(wait)}", flush=True)
                    time.sleep(wait)
            premise = str(candidate.get("premise") or "").strip()
            question = str(candidate.get("question") or "").strip()
            description = (
                "A short from RAYVAN — Stories Beyond the Ordinary.\n\n"
                + premise + ("\n\n" + question if question else "")
                + f"\n\nASTRA-ID: {cid}\n#Shorts"
            )[:5000]
            video_id = youtube.upload(video_path, title, description, synthetic=False, made_for_kids=False)
            last_upload_at = time.monotonic()
            status = {}
            for attempt in range(40):
                status = youtube.status(video_id)
                if status.get("privacyStatus") == "public" and status.get("uploadStatus") == "processed":
                    break
                if status.get("uploadStatus") in ("failed", "rejected"):
                    raise RuntimeError(f"YouTube processing failed for {cid}: {status.get('uploadStatus')}")
                time.sleep(15)
            if status.get("privacyStatus") != "public" or status.get("uploadStatus") != "processed":
                raise RuntimeError(f"YouTube public/processed readback not confirmed for {cid}")
            uploaded_this_run.add(cid)
            receipt["videos"].append({
                "content_id": cid, "title": title, "video_id": video_id,
                "url": "https://www.youtube.com/watch?v=" + video_id,
                "status": "public_processed", "qa": checks,
            })
            print("ASTRA_RUN11_PUBLIC_PROCESSED=" + json.dumps({"content_id": cid, "video_id": video_id}), flush=True)
    Path("run11-upload-receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print("ASTRA_RUN11_RESULT=" + json.dumps({"published": sum(x["status"] == "public_processed" for x in receipt["videos"]), "skipped": sum(x["status"] == "skipped_duplicate" for x in receipt["videos"])}), flush=True)


if __name__ == "__main__":
    main()
