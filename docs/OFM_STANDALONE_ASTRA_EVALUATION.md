# OFM standalone evaluation for ASTRA

Upstream repository: https://github.com/Ebony-Vinyl/dsh-our-free-model  
Pinned source revision: `c7a2562d69cfe7e40e406ca353035b128a0abf86` (OFM v3.2.9, checked 2026-12-29).

## What this smoke test proves

The GitHub Actions workflow checks out the pinned upstream source, installs its
locked dependencies with lifecycle scripts disabled, starts the standalone
service in an ephemeral runner data directory with refresh and native channels
disabled, then verifies:

1. The local health endpoint responds.
2. The service creates its own API key in its isolated data directory.
3. The authenticated OpenAI-compatible `/v1/models` endpoint returns a model
   array.
4. The service process and temporary credentials are removed at job exit.

No API key is committed, no external inference request is sent, and no upstream
account is logged in. This is a local service/API contract test, not proof that
any listed model can currently generate for free.

## ASTRA integration boundary

The standalone service requires Node.js `^22.19.0 || >=24.0.0` and is run from
the full upstream repository; the standalone subdirectory is not currently a
self-contained npm package. The local API uses a separately generated Bearer
key. Keep it bound to loopback for the runner test.

The upstream privacy/network documentation says inference payloads are sent to
the selected upstream lane/provider. Model listing is distinct from inference.
Free-lane terms are not uniform: Kilo's current Auto Free documentation warns
that prompts and outputs may be logged by upstream providers and used to improve
their services; OpenCode's free catalog also describes model-specific trial
and feedback-collection arrangements. A keyless endpoint is therefore not a
privacy guarantee. Review the exact model card and upstream terms immediately
before any live canary; do not assume today's roster or terms remain valid.

ASTRA may send only non-sensitive, public-source-derived task material to a
model whose current terms permit the intended use. Never send private prompts,
account credentials, personal identifiers, private repository contents, secrets,
or unpublished business information through an unverified free lane. Free model
availability, quotas, provider terms, and retention are not guaranteed by the
open-source code.

## Next acceptance gates

- [ ] Local API smoke test passes on the pinned commit.
- [ ] Identify model rows that are actually free and usable without OAuth or
  paid credentials, using upstream source and provider terms.
- [ ] Run one short synthetic inference only after the selected lane's free
  access and terms are verified.
- [ ] Measure latency, output quality, throttling, and failures.
- [ ] Add an ASTRA adapter only after the live free-lane canary succeeds.
- [ ] Keep existing editorial, factual, and publication gates unchanged.

The workflow does not connect OFM to ASTRA production, does not enable any
provider account, and does not publish content.
