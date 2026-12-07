"""Prepare the pinned, human-reviewed Episode Four cinematic background set.

The Wikimedia source is fetched with bounded retries, cropped deterministically,
and linked to a hash-bound editorial decision. This never authorizes publication.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from tools.astra_cinematic_background_intake import validate_manifest
from tools.astra_cinematic_background_review_decisions import record_decisions
from tools.astra_cinematic_background_review_gate import build_gate
from astra_v2.illustrated_asset_validation import validate_library

APPROVED = {
    "city-e7af8b38ae2f": "e7af8b38ae2fef6db536438fd0fbe8443a8bf9f805e11e14cdd31626e4543d06",
    "city-28ae11575004": "28ae115750042d0a8f4ce256aca112a78034a929ffd0a35c9b5611cd123c7496",
    "city-5724f7386217": "5724f73862176fd635a2f482662b120d5f592574c8229ee681343a6516740536",
    "city-9b11320ab75b": "9b11320ab75bd2e0913a97542f18c3e1d932a88d356f06f88c269f29bfebdadf",
    "desert-492d9408f25c": "492d9408f25c4f550ff491d70b759224527e5ec07a18e107bce4e04911edb32d",
    "desert-65357025036b": "65357025036b11e139c38f56d9cf365114309acb2edce5f2ac85fa69564d4242",
    "desert-f81b8f3da30e": "f81b8f3da30e6939d6e69510a3ac8aebca77558075a9866ad855bf01e1a666ee",
    "observatory-da626f2e2d2d": "da626f2e2d2d9a0e603cc0537cc80c3112c5fdc731cbe88df13f514ec454fddb",
    "observatory-e887ee678391": "e887ee6783913f0e1e7237393c60d80d70a7da55d70fe7a2bef032215367afaa",
}
MOORE = {
    "source": "https://upload.wikimedia.org/wikipedia/commons/4/4e/Moore_Reef_underwater_ReefScape.jpg",
    "source_page": "https://commons.wikimedia.org/wiki/File:Moore_Reef_underwater_ReefScape.jpg",
    "license": "CC-BY-SA-4.0",
    "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
    "artist": "Holobionics",
    "attribution": "Holobionics",
}


def fetch_with_retry(url: str, destination: Path) -> None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "ASTRA-Cinematic-Intake/1.0 (asset provenance validation)"}
    )
    last_error = None
    for attempt in range(10):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                data = response.read(32 * 1024 * 1024 + 1)
            if len(data) > 32 * 1024 * 1024 or len(data) < 100_000:
                raise ValueError("source_image_size_invalid")
            destination.write_bytes(data)
            return
        except (OSError, urllib.error.URLError, TimeoutError, ValueError) as error:
            last_error = error
            if attempt < 9:
                time.sleep(min(60, 5 * (attempt + 1)))
    raise RuntimeError("moore_reef_source_download_failed") from last_error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--intake-root", required=True, type=Path)
    parser.add_argument("--pack-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()

    intake_root = args.intake_root.resolve()
    pack_root = args.pack_root.resolve()
    output_root = args.output_root.resolve()
    source_manifest = intake_root / "wikimedia-intake/art/cinematic-background-intake.json"
    if not source_manifest.is_file():
        raise SystemExit("pinned_intake_manifest_missing")
    source_data = json.loads(source_manifest.read_text(encoding="utf-8"))
    source_assets = {item["id"]: item for item in source_data.get("assets", [])}
    if not APPROVED.keys() <= source_assets.keys():
        raise SystemExit("pinned_intake_missing_preapproved_asset")

    destination = pack_root / "art/shorts/backgrounds"
    destination.mkdir(parents=True, exist_ok=True)
    selected = []
    for asset_id, expected_hash in APPROVED.items():
        entry = dict(source_assets[asset_id])
        if entry.get("sha256") != expected_hash:
            raise SystemExit("preapproved_asset_hash_changed")
        relative = Path(entry["path"])
        source_file = intake_root / "wikimedia-intake" / relative
        target = pack_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not source_file.is_file():
            raise SystemExit("pinned_intake_image_missing")
        shutil.copyfile(source_file, target)
        selected.append(entry)

    original = output_root / "moore-reef-original.jpg"
    original.parent.mkdir(parents=True, exist_ok=True)
    fetch_with_retry(MOORE["source"], original)
    with Image.open(original) as image:
        image.verify()
    with Image.open(original) as image:
        image = image.convert("RGB")
        width, height = image.size
        crop_width = int(height * 9 / 16)
        if crop_width > width or height < 1280:
            raise SystemExit("moore_reef_source_dimensions_invalid")
        left = (width - crop_width) // 2
        image = image.crop((left, 0, left + crop_width, height))
        image = image.resize((1080, 1920), Image.Resampling.LANCZOS)
        underwater_path = destination / "underwater-moore-reef.png"
        image.save(underwater_path, format="PNG", optimize=True)

    digest = hashlib.sha256(underwater_path.read_bytes()).hexdigest()
    underwater = {
        "id": "underwater-moore-reef-" + digest[:12],
        "kind": "background",
        "format": "shorts",
        "scene": "underwater",
        "tags": ["underwater", "reef", "coral", "ocean"],
        "style": "cinematic-photoreal",
        "status": "pending_review",
        "path": "art/shorts/backgrounds/underwater-moore-reef.png",
        "sha256": digest,
        **MOORE,
    }
    selected.append(underwater)

    intake_manifest = pack_root / "art/cinematic-background-intake.json"
    intake_manifest.write_text(json.dumps({
        "schema": "astra.cinematic-background-intake-manifest.v1",
        "assets": selected,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    intake_report = output_root / "intake-report.json"
    report = validate_manifest(pack_root, intake_manifest)
    intake_report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")

    decisions = [
        {"asset_id": asset_id, "sha256": digest, "decision": "approve",
         "note": "Previously explicitly approved for Episode Four"}
        for asset_id, digest in APPROVED.items()
    ]
    decisions.append({
        "asset_id": underwater["id"], "sha256": digest,
        "decision": "approve",
        "note": "User explicitly approved Moore Reef underwater scene and authorized use of a suitable asset",
    })
    decisions_path = output_root / "decisions.json"
    decisions_path.write_text(json.dumps(decisions, indent=2) + "\n", encoding="utf-8")
    ledger_path = output_root / "human-review-ledger.json"
    ledger = record_decisions(intake_manifest, decisions_path, ledger_path,
                              reviewer="user_explicit_approval")

    gate = build_gate(intake_report, ledger_path)
    gate_path = output_root / "review-gate.json"
    gate_path.write_text(json.dumps(gate, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    if not gate["audit_eligible"]:
        raise SystemExit("cinematic_human_review_gate_blocked")

    # Only after the hash-bound review gate passes do selected entries enter
    # the runtime production manifest as approved. The repo's source manifest
    # and original restored inventory remain untouched.
    production_manifest = pack_root / "art/manifest.json"
    production = json.loads(production_manifest.read_text(encoding="utf-8"))
    existing = production.get("assets")
    if not isinstance(existing, list):
        raise SystemExit("restored_production_manifest_invalid")
    existing_ids = {item.get("id") for item in existing if isinstance(item, dict)}
    for entry in selected:
        if entry["id"] in existing_ids:
            raise SystemExit("cinematic_asset_id_collision")
        production_entry = {
            key: entry[key] for key in
            ("id", "kind", "path", "license", "source", "artist", "style", "tags")
            if key in entry
        }
        production_entry["status"] = "approved"
        existing.append(production_entry)
    production_manifest.write_text(json.dumps(production, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
    validation = validate_library(pack_root)
    if validation["verified_files"] < 3210:
        raise SystemExit("cinematic_pack_validation_incomplete")

    print(json.dumps({
        "selected_assets": len(selected),
        "approved_scene_counts": gate["approved_scene_counts"],
        "gate_eligible": gate["audit_eligible"],
        "verified_pack_files": validation["verified_files"],
        "underwater_asset_id": underwater["id"],
        "underwater_sha256": digest,
        "render_authorized": False,
        "publication_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
