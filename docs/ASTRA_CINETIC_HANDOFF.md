# ASTRA Cinetic handoff adapter

Cinetic Studio is an agent-directed motion-design skill. It is not a callable renderer API. ASTRA therefore exposes a review-only handoff exporter rather than wiring Cinetic into the production render or publish path.

## What the adapter does

`astra_v2.cinetic_handoff` converts an already-directed ASTRA scene plan into:
- `cinetic-handoff.json`: structured story, approved sources, scene copy, visual intent, and output requirements.
- `CINETIC_BRIEF.md`: a concise creative brief for a Cinetic-capable coding agent or human motion designer.

Example:

```bash
python -m astra_v2.cinetic_handoff \
  --story-json story.json \
  --scene-plan-json scene-plan.json \
  --output-dir runtime-artifacts/cinetic-handoff \
  --narration-path runtime-artifacts/narration.wav
```

The input scene plan must contain `headline`, `speech`, and `visual` for each scene. `min_duration` is preserved as a minimum, not treated as final voice timing. Source URLs are restricted to HTTP(S). The exporter does not fetch media, synthesize audio, call external services, or write to publisher state.

## Boundaries

- The normal ASTRA Studio renderer remains the default and fallback.
- Cinetic outputs must be independently reviewed for factual copy, asset licences, captions, mobile-safe composition, frame rate, audio sync, decoded integrity, and output dimensions.
- Preserve ASTRA narration and scene order unless an editor explicitly approves a change.
- No YouTube OAuth, publishing credentials, signing keys, upload queue, or publishing action is available to this module.
- The exporter is optional and is not invoked by scheduled workflows.
