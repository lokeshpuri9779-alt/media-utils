# ASTRA independent artwork review

AI-generated scene images remain review-only until an independent reviewer signs an exact-scene receipt with Ed25519. The producer and renderer never receive the reviewer's private key.

## Trust model

- The reviewer owns an Ed25519 private key kept offline or on a separate review workstation.
- The producer/renderer is configured with only the trusted base64 raw public key in `ASTRA_ART_REVIEW_PUBLIC_KEY`.
- A signed receipt binds the request digest, image SHA-256, story ID, scene ID, reviewer identity, timestamp, and the two visual attestations.
- The exporter verifies the signature before writing the Studio manifest.
- Studio verifies the signature and receipt digest again at render time, and rechecks the image bytes.
- A valid review receipt is not publication approval. Existing media QA, editorial, and manual publication gates remain unchanged.

## Reviewer key setup

Generate a dedicated reviewer keypair on the review workstation. Keep the private key outside GitHub Actions, producer workspaces, and the repository. Protect the private-key file with owner-only permissions (0600). Publish the base64 raw public key through the deployment's protected configuration as `ASTRA_ART_REVIEW_PUBLIC_KEY`.

Run the local key generator on that workstation:

```bash
python -m astra_v2.artwork_review_keygen \
  --private-key /secure/reviewer-ed25519-private.pem \
  --public-key /secure/reviewer-ed25519-public.b64
```

It refuses to overwrite existing files, writes the private key with mode 0600, and prints only the public key and its fingerprint. Add the contents of the public-key file to the GitHub repository variable `ASTRA_ART_REVIEW_PUBLIC_KEY`. Do not upload or paste the private-key file.

The signer accepts an existing Ed25519 PEM private key and a trusted public-key file containing its base64 raw public key. The signer checks that the two keys match before writing any receipt.

## Review one scene

First inspect the exact PNG at the path recorded in the preproduction JSON. Compare it against the narrated scene, visual prompt, character/prop bible, and neighboring scene images. Only after that inspection, run:

```bash
python -m astra_v2.artwork_review_signoff \
  --preproduction art-preproduction.json \
  --root ./artwork-warehouse \
  --request-sha256 <64-character-request-digest> \
  --private-key /secure/reviewer-ed25519-private.pem \
  --trusted-public-key /secure/reviewer-ed25519-public.b64 \
  --reviewer-id <reviewer-id> \
  --output ./signed-reviews/<request-digest>.json \
  --confirm-visual-review --semantic-match --character-continuity
```

The signer refuses to overwrite an existing receipt, rejects changed image bytes, verifies the private/public key pair, and writes only a signed review decision. It does not approve production or publish.

## Export and render

After signing every reviewable scene, export the complete manifest with the public key configured:

```bash
python -m astra_v2.export_signed_artwork \\
  --preproduction art-preproduction.json \\
  --root ./artwork-warehouse \\
  --reviews-dir ./signed-reviews \\
  --manifest ./artwork-warehouse/art/manifest.json
```

The exporter requires one correctly named signed receipt per reviewable scene, rejects missing, extra, or mismatched receipts, and writes the Studio manifest only after all signatures and image hashes verify. The Studio runtime must use the same trusted public key to load AI-generated artwork.

Never set a private key in a repository secret or CI environment. Never let the producer sign its own generated assets. Do not treat pixel-quality checks, generated metadata, or a successful render as semantic review.


## Flexible visual direction

ASTRA does not impose one universal art style across stories. The visual bible is
scoped to an individual story: each story may use its own human-authored or
human-confirmed medium, visual language, palette, lighting, and atmosphere.
A story's scenes may vary in camera angle, framing, composition, and environment
when those choices serve the exact narrated beat.

The following constraints remain shared across all stories:

- Preserve the exact narrated event and do not invent unsupported characters,
  actions, locations, or prop interactions.
- Keep recurring character identity and important prop details consistent
  within that story unless the source narrative explicitly changes them.
- Keep important subjects and actions legible in the target 9:16 composition.
- Do not add text, logos, watermarks, signatures, or title cards unless an
  explicitly approved creative brief requires them.

A story's style must be supplied or explicitly confirmed by a human; there is
no silent default and no global style lock. AI-generated style or scene
suggestions are proposals only until a human confirms them. These direction
choices do not constitute image review, provenance approval, archive
eligibility, or publication approval. The independent signed-review and
existing editorial/media QA gates remain mandatory.
