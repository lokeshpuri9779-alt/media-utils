# ASTRA reviewed-artwork handoff

This is the operational path from a scene-gap review packet to an immutable, story-scoped artwork bundle. It is deliberately human-gated: packet creation, image generation, file validation, and successful CI do **not** constitute visual approval.

## Current baseline

The repository's `art/manifest.json` currently contains an empty `assets` list. Until real image files and independent review decisions are added, the approved-art source workflow must fail closed and the publisher must not treat artwork as ready.

## 1. Retrieve the exact review packet

1. Open the latest successful **ASTRA V2 - Preload Approved Videos** run.
2. Download each `astra-artwork-gaps-*` artifact.
3. Use the matching lane's `artwork-gap-review-packets/lane-N.json` file. Do not mix packets and reports from different runs.
4. Select one story and copy its exact `content_id`, `scene_id`, authored beat, cast references, and review checklist. The packet is an intake worksheet, not an approval record.

Scene IDs must come from the packet. Never infer an ID from a title, shot number, filename, or visual similarity.

## 2. Prepare real artwork for one complete story

For the first end-to-end trial, use one story with a small, complete set of scene backgrounds. The archive intake expects every scene in the story to be covered; a partial package is rejected.

For every scene asset:

- Save the actual image under `art/assets/reviewed/`.
- Use a PNG background at least 540x960 pixels; keep it text-free and appropriate for a vertical Short.
- Bind it to the exact `story_content_id` and canonical `scene_id` from the packet.
- Record the file's SHA-256, source/provenance, artist, and license.
- Ensure the image depicts the narrated event, not merely a generic setting.
- Check character appearance, pose, props, action, environment, and continuity against the authored beat and neighboring scenes.
- Do not use a contact sheet, sprite atlas, placeholder, procedural geometry, or an unreviewed AI output as a production asset.

The manifest is `art/manifest.json`. Each pending row must include the fields consumed by `astra.asset_library.load_assets`: `id`, `path`, `category`, `tags`, `status`, `source`, `artist`, `license`, `sha256`, `story_content_id`, and `scene_id`. Use `category: "background"` and `status: "pending_review"` before review. Keep asset paths inside the repository.

Example shape (replace every placeholder with verified values; this is not a valid approval):

```json
{
  "assets": [
    {
      "id": "story-id-scene-001-background",
      "path": "art/assets/reviewed/story-id-scene-001.png",
      "category": "background",
      "tags": ["story-specific", "scene-specific"],
      "status": "pending_review",
      "source": "original-artwork",
      "artist": "actual creator",
      "license": "original",
      "sha256": "64-character-lowercase-file-sha256",
      "story_content_id": "exact-content-id-from-packet",
      "scene_id": "exact-scene-id-from-packet"
    }
  ]
}
```

## 3. Record an explicit human decision

Inspect the actual image file at full size. For each asset, create a decision row for `tools/apply_visual_asset_approvals.py` with:

- exact `asset_id` and current `sha256`;
- a real reviewer identifier;
- an ISO-8601 timestamp including timezone;
- `decision` equal to `approve` or `reject`;
- a specific visual-review note of at least 20 characters.

Example decision file:

```json
{
  "decisions": [
    {
      "asset_id": "story-id-scene-001-background",
      "sha256": "64-character-lowercase-file-sha256",
      "reviewer": "reviewer-id",
      "reviewed_at": "2026-12-01T12:00:00Z",
      "decision": "approve",
      "note": "Verified the exact narrated action, scene setting, props and continuity against the source beat."
    }
  ]
}
```

Apply decisions locally:

```bash
python tools/apply_visual_asset_approvals.py art/manifest.json review-decisions.json
python tools/validate_art_assets.py
```

The approval tool checks the current file hash, pending state, reviewer, timezone-aware timestamp, and meaningful note, then writes an audit ledger at `art/review-ledger.json`. A rejection remains rejected. Do not copy approval status from another asset or reuse a previous decision.

## 4. Validate the complete story package

Before distribution, the story package must contain one independently approved background for every canonical scene ID (`001` through the final scene ordinal). Each approval must match the exact story ID, scene ID, and file hash. The archive intake rejects missing scenes, duplicate IDs, orphan decisions, wrong story IDs, hash mismatches, and incomplete semantic/continuity review.

Do not set archive eligibility or publication approval manually. Those are downstream results of validated review and render evidence.

## 5. Run the trusted source and producer workflows

Only after real reviewed artwork is committed to `main`:

1. Run **ASTRA - Independently Approved Artwork Source**. It must validate `art/manifest.json` and upload the `astra-approved-art` artifact.
2. Confirm that run completed successfully on this repository's `main` branch.
3. Run **ASTRA - Publish Independently Approved Artwork**, supplying that exact successful source run ID.
4. Confirm the producer emitted an immutable `astra-approved-art-index-*` receipt.

The producer independently verifies the source workflow identity and run provenance. Do not substitute a fork, feature-branch run, unrelated workflow, manually uploaded ZIP, or untrusted receipt.

## 6. Prove the rendered result before publication

Restore the immutable receipt into the authorized renderer, render the exact story, and inspect the MP4 itself. Require:

- exact story/scene bindings;
- verified asset hashes and provenance;
- all scenes composited;
- compositor usage receipt tied to the final MP4 hash;
- decoded-frame/pixel evidence that the intended artwork appears in the video;
- independent semantic and character-continuity review of the final video;
- all existing editorial, safety, audio, and publisher gates.

A compositor receipt proves that pixels changed; it does not prove that the image tells the right story. Keep publication approval false until independent final-video review and all publisher gates pass.

## Fail-closed rules

- No real artwork or no complete story coverage: stop; do not fabricate assets.
- Missing or uncertain scene identity: return to the source story; do not guess.
- Missing provenance/license or hash mismatch: reject the asset.
- No independent visual review: leave status pending.
- Any semantic, continuity, compositor, or publisher failure: do not publish.
- A successful GitHub Actions run is not evidence that a video was uploaded to YouTube.
