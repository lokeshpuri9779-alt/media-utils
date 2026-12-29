# Agnes clip validation contract

This stage validates an already-downloaded local file. It does not download URLs,
invoke the Agnes API, approve visuals, or publish media.

- FFprobe runs without a shell and has a bounded timeout.
- Candidates are limited to 200 MiB, 1–15 seconds, supported containers and codecs,
  one video stream, and 256–1920 px dimensions.
- Only regular local files are accepted; symbolic links and remote URLs are rejected.
- Returned metadata explicitly sets `publication_approved: false`.
- This is media-integrity/format validation, not a content-safety or visual-relevance verdict.

Run:
`python -m unittest tests.test_agnes_clip_validation -v`
