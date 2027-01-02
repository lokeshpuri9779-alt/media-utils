# Engine / repo upgrades (2027-01-01, ₹0)

Verified locally in a clean venv (Python 3.12) before pinning. Nothing here
changes publishing semantics, safeguards, quota, or approvals.

| Component | Before | After | Verified |
|---|---|---|---|
| Python (workflows) | 3.11/3.12 split | 3.12 everywhere (128 setup steps) | runbook already required 3.12 |
| Node (workflows) | 20/22/24 mixed | 24 where 20 was pinned | Node 20 removed from runners Sep 2026 |
| actions/checkout | v4 (160) | v7 | YAML parse, contract tests |
| actions/setup-python | v5 (127) | v7 + `cache: pip` on all 128 steps | YAML parse |
| actions/upload-artifact | v4 (126) | v7 | contract tests updated |
| actions/download-artifact | v4 (42) | v8 | YAML parse |
| actions/cache (+restore) | v4 (25) | v6 | YAML parse |
| actions/setup-node | v4 (6) | v7 | YAML parse |
| Pillow | 11.3.0 | 12.3.0 | render/variety/animation suites |
| numpy | 2.2.6 | 2.4.6 | same |
| httpx | 0.28.1 | 0.29.0 | suites |
| imageio-ffmpeg | 0.6.0 | 0.8.2 (bundled FFmpeg 9.0.2) | media_qa suite |
| av | 18.1.0/18.1.1 mismatch | 18.1.1 aligned | import + suites |
| kokoro-onnx | 0.6.1 | 0.7.0 | import (model files unchanged) |
| onnxruntime | 1.30.0 | 1.32.0 | import |
| cryptography | 46.0.1 | 51.0.1 | signing suites (17 tests) |
| pytest / PyYAML | 8.3.4 / 6.0.2 | 8.4.2 / 6.0.5 | all suites run under them |
| boto3 (optional) | 1.43.114 | 1.45.11 | import |
| Dependabot | github-actions only | + pip (root, integrations) | config |
| pytest config | none | pytest.ini (testpaths=tests) | suites |
| pip caching | 19/116 workflows | all setup-python steps | YAML parse |

Inline workflow pins (`Pillow>=10,<12`, `cryptography==46.0.1`,
`httpx==0.28.1`) updated to match.

## Deferred (risk / needs separate verification)
- Python 3.13/3.14: wheel coverage for kokoro-onnx/av/opencv unverified.
- Pillow 13, numpy 2.5/2.6, opencv 5.x, huggingface-hub 2.x,
  llama-cpp-python 0.3.38, faster-whisper PyPI 1.2.1 (git pin kept):
  major bumps needing render/ASR/story-engine revalidation.
- Qwen model revision: unchanged (cache keys/wheelhouse depend on it).
- Composite actions: pip caching now uniform; extracting a composite
  setup action across 146 workflows is a follow-up refactor, not a bump.
- Dead workflows (`if: false` legacy publishers ×6): left disabled by
  design — deleting them is an owner decision, not an upgrade.
- actions/github-script v7 and astral-sh/setup-uv v6: kept (no verified
  newer floating major at audit time).
- System FFmpeg via apt on runners: version follows ubuntu-24.04 image;
  bundled imageio-ffmpeg upgraded above is the pinned path.

## Upload note
144 workflow files changed mechanically (action majors, Python 3.12,
pip cache), including the five GitHub-automation workflows and the
parallel-caption-batch checkout added after the original upgrade commit. They need web upload (GitHub App lacks workflows permission)
or a Dependabot-style PR; requirements/docs/tests can go via normal push.
