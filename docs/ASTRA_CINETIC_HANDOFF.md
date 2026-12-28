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


## ASTRA-rendered canary path

`tools/cinetic_candidate_renderer.py` now has a strict source-MP4 mode. It consumes the already-rendered ASTRA MP4 and its matching `.captions.json` sidecar, extracts the original narration audio stream, and maps Cinetic scene changes from the sidecar's exact `scene_id` and caption timestamps. It does not synthesize replacement narration or estimate scene boundaries from word counts.

Example:

```bash
python tools/cinetic_candidate_renderer.py \
  --handoff runtime-artifacts/cinetic-handoff/cinetic-handoff.json \
  --source-mp4 output/science_explained/rayvan-short.mp4 \
  --captions-json output/science_explained/rayvan-short.captions.json \
  --scripts third_party/cinetic/skills/cinetic-studio/scripts \
  --font /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf \
  --output runtime-artifacts/cinetic/review-only-cinetic.mp4
```

The handoff preserves the source ASTRA scene IDs so the caption sidecar can be matched without guessing. The source MP4 must contain a decodable, non-silent narration stream, and every handoff scene must have caption timing coverage. The output is review-only and still requires the renderer acceptance gate and human visual/editorial review. The isolated CI test uses synthetic fixture media to validate the mechanics; it is not evidence that a live ASTRA production artifact has already passed the Cinetic canary.
