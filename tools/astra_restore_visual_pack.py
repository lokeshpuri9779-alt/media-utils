"""Safely restore and validate the original ASTRA dual-format asset pack."""
from __future__ import annotations
import argparse
import json
import shutil
from pathlib import Path
from zipfile import ZipFile
from astra_v2.illustrated_asset_validation import validate_library


def restore(archive: Path, destination: Path, expected: int = 3200):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError("corrupt asset archive")
        names = z.namelist()
        if len(names) > expected + 100:
            raise ValueError("unexpected asset archive size")
        for member in z.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(destination) or not member.filename.startswith("art/"):
                raise ValueError("unsafe asset archive path")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if member.file_size > 16 * 1024 * 1024:
                raise ValueError("oversized asset archive member")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
    report = validate_library(destination)
    if report["verified_files"] != expected:
        raise ValueError("asset count mismatch")

    manifest_path = destination / "art/manifest.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest_data.get("assets")
    if not isinstance(entries, list) or len(entries) != expected:
        raise ValueError("legacy_original_manifest_count_mismatch")
    approved = 0
    for entry in entries:
        trusted_original = (
            entry.get("kind") == "background"
            and entry.get("license") == "original"
            and entry.get("source") == "ASTRA visual_artifact_library procedural generator"
            and entry.get("artist") == "ASTRA original procedural generator"
            and "background" in entry.get("tags", [])
        )
        if not trusted_original:
            raise ValueError("legacy_asset_provenance_not_trusted")
        if entry.get("status") not in (None, "approved"):
            raise ValueError("legacy_asset_has_conflicting_approval_status")
        entry["status"] = "approved"
        approved += 1

    manifest_path.write_text(
        json.dumps(manifest_data, indent=2, sort_keys=True) + "\\n",
        encoding="utf-8",
    )
    report = validate_library(destination)
    if report["verified_files"] != expected or approved != expected:
        raise ValueError("legacy_original_asset_approval_migration_failed")
    print(f"ASTRA_ASSET_PACK_RESTORED={report['verified_files']}")
    print(f"ASTRA_ASSET_PACK_LEGACY_ORIGINALS_APPROVED={approved}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--expected", type=int, default=3200)
    args = parser.parse_args()
    restore(args.archive, args.destination, args.expected)
