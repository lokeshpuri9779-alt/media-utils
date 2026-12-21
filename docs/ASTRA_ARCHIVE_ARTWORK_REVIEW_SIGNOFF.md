# ASTRA archived artwork review signoff

Archived artwork is pending review when it leaves the producer. A storage receipt proves that bytes were archived and can be restored; it does not approve those bytes. The archived-artwork workflow now requires an independent Ed25519 receipt for every scene it accepts.

## Review procedure

1. Restore the archive receipt into a disposable preview workspace using `astra.artwork_restore`. This restores files as `pending_review`; it does not approve them.
2. Open and inspect each exact PNG. Compare it with the corresponding narration, scene prompt, story identity, and continuity references.
3. For each scene, sign the archive row against the local image whose SHA-256 matches the immutable remote artifact.
4. Pass the resulting decisions JSON to the reviewed-video preparation workflow.

Example for one scene:

```bash
python -m astra_v2.archive_artwork_review_signoff \
  --receipt artwork_reviews/archive-receipt.json \
  --asset-id scene-001 \
  --image /secure/review-preview/art/scene-001.png \
  --private-key /secure/reviewer-ed25519-private.pem \
  --trusted-public-key /secure/reviewer-ed25519-public.b64 \
  --reviewer-id reviewer-01 \
  --decisions artwork_reviews/signed-decisions.json \
  --confirm-visual-review --semantic-match --character-continuity
```

The signer checks the local image against the immutable archive digest, binds the signature to the archive row (including remote artifact locator), story and scene IDs, reviewer identity and visual attestations, verifies the private/public key pair, and refuses duplicate decisions. It does not grant production approval or publish.

Run the command separately for every scene after inspecting it. The decisions file is a mapping from archive asset ID to signed review document.

## Workflow configuration

Configure the base64 raw Ed25519 public key as the GitHub Actions variable `ASTRA_ART_REVIEW_PUBLIC_KEY`. The reviewed-artwork workflow uses that public key for both intake validation and renderer-time verification. The private key must remain on the independent review workstation; never add it to repository secrets or CI.

The archive intake and restore code reject legacy unsigned approval dictionaries. A valid signed review remains distinct from production approval, video QA, and publication authorization.
