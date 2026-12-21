"""Export a complete Studio artwork manifest from offline Ed25519 review receipts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from astra_v2.omniroute_image_assets import export_reviewed_render_manifest


def export_signed_artwork(*, preproduction_path, root, reviews_dir, manifest_path):
    preproduction = json.loads(Path(preproduction_path).read_text(encoding="utf-8"))
    if not isinstance(preproduction, dict) or not isinstance(preproduction.get("assets"), list):
        raise ValueError("invalid_artwork_preproduction_manifest")
    assets = preproduction["assets"]
    if not assets:
        raise ValueError("no_preproduction_artwork_assets")
    expected = {}
    for row in assets:
        if not isinstance(row, dict) or row.get("status") not in ("review_only", "cached_review_only"):
            raise ValueError("preproduction_contains_unresolved_scene")
        request_id = row.get("request_sha256")
        if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{64}", request_id):
            raise ValueError("preproduction_request_identity_invalid")
        if request_id in expected:
            raise ValueError("duplicate_preproduction_request_identity")
        expected[request_id] = row

    directory = Path(reviews_dir).resolve()
    if not directory.is_dir():
        raise ValueError("signed_artwork_review_directory_missing")
    signed_reviews = {}
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("unsafe_signed_artwork_review_file")
        request_id = path.stem
        if request_id not in expected:
            raise ValueError("orphaned_signed_artwork_review")
        if request_id in signed_reviews:
            raise ValueError("duplicate_signed_artwork_review")
        document = json.loads(path.read_text(encoding="utf-8"))
        record = document.get("record") if isinstance(document, dict) else None
        if not isinstance(record, dict) or record.get("request_sha256") != request_id:
            raise ValueError("signed_artwork_review_filename_mismatch")
        signed_reviews[request_id] = document

    if set(signed_reviews) != set(expected):
        raise ValueError("complete_independent_scene_review_required")
    result = export_reviewed_render_manifest(
        preproduction, root, signed_reviews, manifest_path)
    return {**result, "status": "signed_artwork_manifest_exported",
            "reviewed_scenes": len(signed_reviews), "production_approved": False,
            "publisher_eligible": False, "published": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preproduction", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--reviews-dir", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    result = export_signed_artwork(
        preproduction_path=args.preproduction, root=args.root,
        reviews_dir=args.reviews_dir, manifest_path=args.manifest)
    print("ASTRA_SIGNED_ARTWORK_EXPORT=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
