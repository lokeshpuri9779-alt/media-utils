"""Build a hash-verified, human-only review ZIP from a pending ASTRA visual pack.

This command never changes source manifests or approves assets. It copies a small,
evenly sampled set of pending Shorts backgrounds into a review-only archive.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path, PurePosixPath

SCENES = ("observatory", "city", "underwater")
PER_SCENE = 6
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ASSET_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_source(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise ValueError("asset_path_required")
    parts = relative.split("/")
    if (relative.startswith("/") or "\\" in relative or "\x00" in relative
            or any(part in ("", ".", "..") for part in parts)):
        raise ValueError("asset_file_missing_or_unsafe")
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
        raise ValueError("asset_file_missing_or_unsafe")
    return candidate


def _write_deterministic(archive: zipfile.ZipFile, name: str, content: bytes | str) -> None:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, content)


def build_review_packet(manifest_path: Path, output_path: Path) -> dict:
    manifest_path, output_path = Path(manifest_path), Path(output_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("assets"), list):
        raise ValueError("invalid_visual_asset_manifest")
    root = manifest_path.parent.parent.resolve()
    selected = []
    seen_asset_ids = set()

    for scene in SCENES:
        candidates = []
        for row in manifest["assets"]:
            if not isinstance(row, dict):
                continue
            if (row.get("kind") != "background" or row.get("format") != "shorts"
                    or row.get("scene") != scene or row.get("status") != "pending_review"):
                continue
            asset_id, digest = row.get("id"), row.get("sha256")
            if not isinstance(asset_id, str) or not ASSET_ID_PATTERN.fullmatch(asset_id):
                raise ValueError("invalid_asset_id")
            if asset_id in seen_asset_ids:
                raise ValueError(f"duplicate_asset_id:{asset_id}")
            seen_asset_ids.add(asset_id)
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("invalid_asset_sha256")
            source = _safe_source(root, row.get("path"))
            if source.read_bytes()[:8] != PNG_SIGNATURE:
                raise ValueError("asset_is_not_png")
            if _sha256(source) != digest:
                raise ValueError(f"asset_hash_mismatch:{asset_id}")
            candidates.append((asset_id, row, source))

        candidates.sort(key=lambda item: item[0])
        if len(candidates) < PER_SCENE:
            raise ValueError(f"insufficient_pending_candidates:{scene}")
        # Evenly sample the sorted inventory; this avoids selecting six adjacent variants.
        indexes = [round(i * (len(candidates) - 1) / (PER_SCENE - 1))
                   for i in range(PER_SCENE)]
        selected.extend(candidates[index] for index in indexes)

    assets, payloads = [], {}
    for asset_id, row, source in selected:
        package_file = f"assets/{asset_id}.png"
        record = {
            "id": asset_id, "kind": "background", "scene": row["scene"],
            "format": "shorts", "status": "pending_review",
            "sha256": row["sha256"], "path": row["path"],
            "package_file": package_file,
            "source": row.get("source", ""), "artist": row.get("artist", ""),
            "license": row.get("license", ""), "style": row.get("style", ""),
            "tags": row.get("tags", []),
            "reviewer": None, "reviewed_at": None,
            "review_decision": None, "review_note": None,
        }
        assets.append(record)
        payloads[package_file] = source.read_bytes()

    shortlist = {
        "schema": "astra.visual.asset.review-shortlist.v1",
        "status": "pending_independent_human_review",
        "production_approved": False,
        "publication_approved": False,
        "asset_count": len(assets),
        "assets": assets,
    }
    decisions = {
        "schema": "astra.visual.asset.review-decisions.v1",
        "decisions": [
            {
                "asset_id": asset["id"], "sha256": asset["sha256"],
                "decision": "", "reviewer": "", "reviewed_at": "",
                "review_note": "",
            }
            for asset in assets
        ],
        "instructions": (
            "Add one decision per reviewed asset. Use exact asset_id and sha256. "
            "Include reviewer, ISO-8601 reviewed_at with timezone, decision approve/reject, "
            "and a specific visual review note of at least 20 characters. "
            "Hash validation is not visual approval."
        ),
    }
    readme = """# ASTRA Shorts background review packet

This packet contains 18 original procedural background candidates: six each for
observatory, city, and underwater environments. All are pending review.

1. Inspect every image at full size against its intended scene use.
2. Check that it depicts the named environment clearly and is compositionally useful.
3. Record approve/reject, reviewer, timezone-aware timestamp, and a specific note
   in review-decisions.template.json. Preserve the exact asset ID and SHA-256.
4. Do not approve an image based only on its hash, filename, or generated origin.
5. Return the completed decisions and this unchanged packet to the project owner.

This packet does not alter the production manifest, grant publication approval,
or trigger a render or upload. Approved assets still require the repository's
hash-bound approval workflow and story-specific visual QA.
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_deterministic(archive, "README.md", readme)
        _write_deterministic(
            archive, "review-shortlist.json",
            json.dumps(shortlist, indent=2, sort_keys=True) + "\n",
        )
        _write_deterministic(
            archive, "review-decisions.template.json",
            json.dumps(decisions, indent=2, sort_keys=True) + "\n",
        )
        for name in sorted(payloads):
            _write_deterministic(archive, name, payloads[name])
    return {"path": str(output_path), "assets": len(assets),
            "scenes": list(SCENES), "automatic_approval": False,
            "publication_approval": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_review_packet(args.manifest, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
