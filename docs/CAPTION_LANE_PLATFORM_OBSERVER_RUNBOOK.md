# ASTRA caption-lane platform observer runbook

## Purpose and safety boundary

`astra_v2.caption_lane_platform_observer` performs read-only YouTube Data API checks and signs a short-lived platform-preflight receipt. It does not upload, enqueue, alter durable state, dispatch GitHub Actions, or create production approval.

Run it on a trusted local machine. The observer private key must remain on that machine and must be different from the human publish-authorizer key. Never put the observer private key or OAuth refresh token in the repository, an Actions secret, an artifact, or a release bundle.

The observer requires the exact local staging bundle containing:
- `caption-lane-queue-preview.json`
- `caption-lane-fresh-preflight.json`

It creates `platform-preflight.json` in that same staging directory, using exclusive creation. Existing receipts are never overwritten.

## 1. Install dependencies

From the repository root, use Python 3.12 and the pinned dependencies:

```bash
python -m pip install 'httpx==0.28.1' 'cryptography==46.0.1'
```

## 2. Create and register the observer key

Generate an Ed25519 key locally. Keep the private file outside the repository:

```bash
umask 077
openssl genpkey -algorithm ED25519 -out "$HOME/astra-caption-observer-private.pem"
chmod 600 "$HOME/astra-caption-observer-private.pem"
```

Export the matching raw public key as base64 (the observer expects 32 raw bytes, not PEM):

```bash
python - <<'PY'
import base64
from pathlib import Path
from cryptography.hazmat.primitives import serialization
key = serialization.load_pem_private_key(
    Path.home().joinpath("astra-caption-observer-private.pem").read_bytes(),
    password=None,
)
raw = key.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw
)
Path.home().joinpath("astra-caption-observer-public-key.base64").write_text(
    base64.b64encode(raw).decode("ascii") + "\n", encoding="ascii"
)
PY
```

Register that exact base64 value as the trusted `ASTRA_CAPTION_PLATFORM_PUBLIC_KEY` repository secret used by the release-bundle verifier. Keep a protected local copy for the observer's `--observer-public-key` argument. Do not rotate the key without updating the trusted verifier key at the same time.

## 3. Prepare read-only YouTube OAuth

Use a refresh token whose granted OAuth scope is exactly:

```
https://www.googleapis.com/auth/youtube.readonly
```

The observer calls Google's token-info endpoint and fails closed if the returned YouTube scope set is not exactly that read-only scope. Do not reuse a token with upload, edit, or broader YouTube permissions for this observer.

Provide credentials only in the local shell environment:

```bash
export YOUTUBE_CLIENT_ID='...'
export YOUTUBE_CLIENT_SECRET='...'
export YOUTUBE_REFRESH_TOKEN='...'
```

Do not paste credentials into ChatGPT, commit them, or save them in shell history. Prefer a local secret manager or a protected environment file excluded from version control.

## 4. Verify the channel and Studio attestations

The configured channel ID in the current release workflow is `UCc9fHSuRnqq_C2C0DpLyRRg`. Confirm the intended account/channel in YouTube Studio before running the observer.

YouTube Data API does not provide an authoritative channel daily-upload-limit field or a complete view of uncommitted/resumable upload sessions. Therefore, before each run:

1. Check the current daily upload limit shown in YouTube Studio for the channel/account.
2. Check that there are no in-flight or resumable uploads that are not represented as visible YouTube video resources.
3. Record the Studio daily limit as an integer. Do not substitute a generic YouTube API quota, project quota, or assumed platform limit.
4. Use the two explicit confirmation switches only after those checks.

The observer counts public uploads in a rolling 24-hour window. This is a conservative local publication policy count, not a claim that YouTube's own limit resets on that exact window.

## 5. Run against a local staging bundle

The staging directory must already contain the two preview files named above. The preview must bind the exact candidate, MP4 and captions digests. The observer reads the complete uploads playlist and video status details; it fails closed on incomplete pagination, missing video details, API errors, wrong channel, duplicate candidate ID/title, visible processing uploads, or spacing/quota policy blocks.

Example:

```bash
python -m astra_v2.caption_lane_platform_observer \
  --bundle /absolute/path/to/caption-staging \
  --output /absolute/path/to/caption-staging/platform-preflight.json \
  --expected-channel-id UCc9fHSuRnqq_C2C0DpLyRRg \
  --observer-id local-caption-observer-01 \
  --daily-limit 5 \
  --confirm-studio-daily-limit \
  --confirm-no-pending-resumable-sessions \
  --observer-private-key "$HOME/astra-caption-observer-private.pem" \
  --observer-public-key "$HOME/astra-caption-observer-public-key.base64" \
  --serial-journal "$STAGING/serial-journal.json" \
  --serial-candidate "$STAGING/candidate.json"
```

The daily limit in this example is illustrative only; enter the actual value verified in Studio. Store the public-key file as one base64 line, without PEM headers. For nine-lane serial work, supply both serial arguments: the observer independently reruns the just-in-time validator against the journal, candidate, and exact fresh-preflight file, then includes the resulting gate digest in its signed receipt. Supplying only one serial argument is rejected. The arguments remain optional for the existing non-serial one-item observer path.

A successful result reports `caption_lane_platform_preflight_signed_read_only`. The receipt expires after 55 seconds. Treat it as one-use evidence: do not reuse it after any candidate, preview, fresh-preflight, media, channel, or durable-state change. Re-run the complete fresh-preflight and observer sequence if it expires or any bound input changes.

## 6. Verify the receipt

The release-bundle workflow verifies the receipt against `ASTRA_CAPTION_PLATFORM_PUBLIC_KEY` and the expected channel ID. For an independent local check, run:

```bash
python -m astra_v2.caption_lane_platform_preflight \
  --bundle /absolute/path/to/caption-staging \
  --receipt /absolute/path/to/caption-staging/platform-preflight.json \
  --trusted-public-key "$HOME/astra-caption-observer-public-key.base64" \
  --expected-channel-id UCc9fHSuRnqq_C2C0DpLyRRg
```

The verifier also checks that the receipt is fresh and that its preview/fresh-report/media hashes match the bundle. When present, the optional `serial_jit_gate_sha256` field is covered by the observer's Ed25519 signature; the observer computes it only after revalidating the journal-bound next-lane gate.

## Important workflow integration note

The current GitHub release-bundle workflow accepts an artifact that already contains `platform-preflight.json`, release authorization, and publish authorization. It does not run this observer or the local human signer itself. The observer runbook is therefore a local staging step; do not dispatch the release-bundle workflow with an incomplete artifact. Keep the release bundle, human authorization, and publisher steps separate and preserve all existing approvals and explicit live-publish controls.

## What this observer does not prove

- It cannot retrieve YouTube's actual channel daily-upload cap through the Data API; the daily cap is an operator attestation from Studio.
- It cannot see every client-side resumable upload session; the no-session check is an operator attestation.
- YouTube does not return the original uploaded media's SHA-256. Candidate ID and normalized title are used for duplicate detection; the media digests in the receipt bind the local reviewed files, not a platform-returned copy.
- It does not authorize production, write queue state, or publish anything.
