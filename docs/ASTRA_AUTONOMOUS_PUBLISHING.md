# ASTRA autonomous publishing mode

The verified YouTube publisher runs with `ASTRA_AUTONOMOUS_PUBLISHING=1`.

This mode removes human-only prerequisites from candidate intake:
- no external editorial reviewer record or hash-bound manual approval manifest is required;
- no independent full-video reviewer signature is required;
- no independent artwork signature is required as a general publisher prerequisite.

This does not convert every generated proposal into an eligible upload. Candidates must still pass production readiness, editorial structure, scene-capability, renderer eligibility, factual/source checks where applicable, novelty and duplicate-history checks, burned-in caption QA, media/render validation, YouTube policy and metadata checks, daily upload limits, upload spacing, quota handling, and state reconciliation. Candidates that fail those machine gates remain blocked.

Autonomous mode is explicit in the publisher workflow. It does not authorize paid API usage, disable YouTube rate limits, retry indeterminate uploads, or publish failed renders. It does not change any already-published video.

The independent review and signing tools remain available for optional diagnostics or separately governed workflows; they are no longer mandatory gates for the standard autonomous publisher.
