"""Bind a finalized ASTRA MP4 digest to its caption sidecar for downstream review.

This is provenance binding, not checksum bypass: an existing conflicting digest
is rejected, and all caption/scene coverage prerequisites remain mandatory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


def bind(manifest_path: str | Path, video_path: str | Path) -> dict:
    manifest_file, video_file = Path(manifest_path), Path(video_path)
    if not manifest_file.is_file() or not video_file.is_file():
        raise FileNotFoundError("caption_manifest_or_source_video_missing")
    if video_file.stat().st_size <= 0:
        raise ValueError("source_video_empty")

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("caption_manifest_must_be_object")
    if (manifest.get("fps") != 30
            or manifest.get("burned_in") is not True
            or manifest.get("caption_coverage_complete") is not True
            or manifest.get("scene_caption_coverage_complete") is not True):
        raise ValueError("caption_manifest_review_prerequisites_failed")
    rows = manifest.get("captions")
    if not isinstance(rows, list) or not rows:
        raise ValueError("caption_manifest_cues_missing")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("caption_manifest_cue_invalid")
        scene_id = str(row.get("scene_id") or "").strip()
        caption = " ".join(str(row.get("caption") or "").split())
        try:
            start, end = float(row.get("start")), float(row.get("end"))
        except (TypeError, ValueError):
            raise ValueError("caption_manifest_timing_invalid") from None
        if (not scene_id or not caption or not math.isfinite(start)
                or not math.isfinite(end) or start < 0 or end <= start):
            raise ValueError("caption_manifest_cue_invalid")

    digest = hashlib.sha256()
    with video_file.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    existing = manifest.get("source_video_sha256")
    if existing and existing != actual:
        raise ValueError("caption_manifest_existing_source_video_sha256_mismatch")
    manifest["source_video_sha256"] = actual
    manifest_file.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {"source_video_sha256": actual, "caption_count": len(rows),
            "manifest": str(manifest_file), "source_video": str(video_file)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--video", required=True)
    args = parser.parse_args()
    print(json.dumps(bind(args.manifest, args.video), sort_keys=True))


if __name__ == "__main__":
    main()
