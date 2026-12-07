# ASTRA cinematic background human review

This workflow creates a review artifact. Candidate images remain pending until a person inspects them and records a decision.

## Review procedure

1. Open the `astra-cinematic-background-review-pack` artifact from the GitHub Actions run.
2. Inspect `review-packet/scene-background-review-contact-sheet.jpg` and the accompanying queue and intake report.
3. Check each candidate's source page, creator, licence, attribution and image suitability. The contact sheet is a visual index, not a substitute for checking the source page and licence terms.
4. Edit `review-packet/human-review-decisions-template.json`. For each asset, set `decision` to exactly `approve`, `reject`, or `hold`; add a concise note if useful. Do not change `asset_id` or `sha256`. Remove no entries merely to imply approval: an omitted entry means no decision was recorded.
5. Keep the edited file and identify the actual reviewer. Run the ledger command against the exact intake manifest and edited template:

```bash
python -m tools.astra_cinematic_background_review_decisions \
  --manifest runtime-artifacts/wikimedia-intake/art/cinematic-background-intake.json \
  --decisions runtime-artifacts/wikimedia-intake/review-packet/human-review-decisions-template.json \
  --reviewer "REVIEWER NAME" \
  --output runtime-artifacts/wikimedia-intake/review-packet/human-review-ledger.json
```

6. Preserve the ledger with the reviewed artifact. The ledger verifies asset IDs, exact SHA-256 hashes, pending status and one decision per asset.

## Safety boundaries

- `approve` means human editorial review only.
- The decision ledger is separate from production manifests.
- Recording a decision does not authorize rendering, production selection, or publication.
- No decision is inferred from image acquisition, CI success, a contact sheet, or an empty template.
- Review only assets whose image and source/licence information you actually inspected.
