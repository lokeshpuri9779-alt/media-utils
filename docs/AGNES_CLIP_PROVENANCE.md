# Agnes local clip provenance receipt

This module is an offline bridge between an already downloaded local candidate,
the FFprobe validator, and ASTRA's later review workflow.

- It never downloads a URL or contacts Agnes.
- It requires successful local validation and rejects metadata that claims approval.
- It records provider, model, task ID, file SHA-256, media metadata, and decoded
  RGB fingerprints for first, midpoint, and near-end sample frames.
- It detects a candidate that changes between validation and receipt creation.
- It marks visual review as pending and publication approval as false.

The three decoded samples are evidence of those sample frames only. They do not
prove every frame is valid, establish semantic relevance, or replace full-video
renderer acceptance and human visual review.

Run:
```sh
python -m unittest tests.test_agnes_clip_provenance -v
```
