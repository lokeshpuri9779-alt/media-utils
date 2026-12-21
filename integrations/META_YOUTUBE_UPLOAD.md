# ASTRA Meta-to-YouTube handoff (opt-in)

This pipeline does not generate Meta AI clips automatically. Provide licensed/exported
`scene_001.mp4`, `scene_002.mp4`, ... matching the scene count in the manifest.

Run from the repository root with FFmpeg installed:

```bash
python -m integrations.meta_pipeline --manifest story.json --clips clips --output-dir out
python -m integrations.meta_publish_handoff --video out/final.mp4 --handoff out/handoff.json --title "Episode title"
python -m integrations.meta_verify_handoff out/handoff.json
python -m integrations.meta_youtube_upload --handoff out/handoff.json
```

The last command is **dry-run only**. It will not upload.

For an explicitly approved upload, install the optional dependencies and supply
an existing authorized OAuth user-token JSON containing the YouTube upload scope:

```bash
python -m pip install -r integrations/requirements-youtube.txt
export ASTRA_YOUTUBE_CHANNEL_ID="YOUR_EXPECTED_CHANNEL_ID"
python -m integrations.meta_youtube_upload --handoff out/handoff.json --token /secure/path/token.json --execute --privacy private
```

On Windows PowerShell, use `$env:ASTRA_YOUTUBE_CHANNEL_ID="YOUR_EXPECTED_CHANNEL_ID"` instead of `export`. The OAuth token must support reading the authenticated channel identity as well as uploading; otherwise execution fails closed.

An executed handoff consumes a one-time local attempt marker beside the handoff file (`.youtube-upload-attempt.json`) before the first transfer. A rerun with that same handoff path is blocked, including after an uncertain timeout. This is a local, path-bound guard, not a cross-machine deduplication ledger: do not copy or move the handoff to bypass a consumed marker. Inspect YouTube Studio and resolve the consumed attempt manually; do not delete the marker just to retry. Keep the attempt and result records for audit.

The uploader defaults to **private**. It does not discover OAuth credentials,
exchange authorization codes, create a scheduler, or upload without `--execute`.
Never commit OAuth credentials or tokens to GitHub. YouTube quota limits and
authorization failures are not bypassed. A successful dry-run is not evidence
of a live upload.

Tests (no YouTube calls):

```bash
python -m unittest tests.test_meta_youtube_upload tests.test_meta_pipeline -v
```

The commands above do not start GitHub Actions. Repository CI separately runs the uploader's no-network regression tests; passing CI is not evidence of a live upload.
