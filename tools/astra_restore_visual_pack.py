"""Safely restore and validate the original ASTRA dual-format asset pack."""
from __future__ import annotations
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile
from astra_v2.illustrated_asset_validation import validate_library


def _approve_original_backgrounds(destination: Path):
    """Apply the project owner's explicit approval to ASTRA-owned original backgrounds only.

    This does not approve foreground art, third-party material, or generated
    scene-specific illustrations. Integrity and provenance are checked first.
    """
    manifest_path = destination / "art" / "manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = data.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError("empty original background manifest")
    for entry in assets:
        if (not isinstance(entry, dict)
                or entry.get("kind") != "background"
                or entry.get("license") != "original"
                or entry.get("source") != "ASTRA visual_artifact_library procedural generator"
                or entry.get("artist") != "ASTRA original procedural generator"):
            raise ValueError("asset outside explicitly approved original-background scope")
    for entry in assets:
        entry["status"] = "approved"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                     dir=manifest_path.parent,
                                     prefix=".manifest-", suffix=".tmp",
                                     delete=False) as handle:
        temporary = Path(handle.name)
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    try:
        temporary.replace(manifest_path)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"ASTRA_ORIGINAL_BACKGROUNDS_APPROVED={len(assets)}")
    return len(assets)


def restore(archive: Path, destination: Path, expected: int = 3200,
            approve_original_backgrounds: bool = False):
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
    if approve_original_backgrounds:
        if any(asset["kind"] != "background" for asset in report["assets"]):
            raise ValueError("approved pack contains non-background assets")
        _approve_original_backgrounds(destination)
        # Revalidate the bytes and manifest after the explicit approval write.
        report = validate_library(destination)
    print(f"ASTRA_ASSET_PACK_RESTORED={report['verified_files']}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--expected", type=int, default=3200)
    parser.add_argument("--approve-original-backgrounds", action="store_true")
    args = parser.parse_args()
    restore(args.archive, args.destination, args.expected,
            approve_original_backgrounds=args.approve_original_backgrounds)
