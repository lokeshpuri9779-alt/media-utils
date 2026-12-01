# ASTRA generated art assets

ASTRA consumes individual production-ready files, not a composite overview sheet.

## Production asset requirements

- Characters, props, overlays: transparent PNG with usable alpha, minimum 256×256 source pixels.
- Backgrounds: clean, text-free vertical PNG, minimum 540×960 pixels.
- Every manifest entry must be approved; paths must stay inside this repository.
- Story-specific archive backgrounds must bind to the exact `story_content_id` and canonical `scene_id`.
- Record SHA-256, source/provenance, artist, and license for every asset.

Run `python tools/validate_art_assets.py` before rendering. Low-resolution atlas thumbnails, opaque foregrounds, missing files and unsafe paths are rejected.

## Human review is mandatory

The current `art/manifest.json` is intentionally empty. Procedural backgrounds and contact-sheet thumbnails are not production-approved scene art.

For a scene-specific reviewed-art package:

1. Retrieve the exact lane review packet from a successful ASTRA preload artifact.
2. Add actual image files under `art/assets/reviewed/` and register them as `pending_review`.
3. Inspect each image against its exact authored beat, cast/design references, action, props, environment, and adjacent-scene continuity.
4. Record a hash-bound file decision using `tools/apply_visual_asset_approvals.py`. This records technical file approval and an audit note; it does not independently prove semantic match or character continuity.
5. Complete the separate story/scene semantic and continuity decision required by `astra_v2.reviewed_artwork_intake.validate_package`.
6. Validate complete story coverage before running the trusted source and producer workflows.

See [ASTRA artwork review handoff](../docs/ASTRA_ARTWORK_REVIEW_HANDOFF.md) for the manifest fields, decision format, commands, and end-to-end fail-closed workflow.

Approval of a file's integrity or provenance alone is not semantic approval. No asset becomes archive-eligible or publishable merely because it passes a technical validator.
