# Fiction transition planner (opt-in, not yet wired into rendering)

## Audit: how fiction beats join today (base 9357ccf)

Fiction beats are joined by **hard cuts**; there is no cross-beat blend
anywhere in the pipeline (no `xfade` usage existed in the repo).

- `studio_renderer.py:1415-1417` — `render_frame` selects exactly one
  shot per frame (`t < s['end']`) and resets the beat-local clock
  `u = t - s['start']`.
- `studio_renderer.py:1491` — `transition_layer` (1261) and
  `_micro_scene_transition` run only when `genre != 'fiction'`; the
  ink-dark cut blend at `studio_renderer.py:1571` is likewise
  non-fiction only. Fiction was excluded after full-height colour
  wipes appeared as purple flashes (guarded by
  `astra_v2/fiction_visual_guard.py`).
- Pose/camera reset at every cut: `draw_story_frame(im, s, u, ...)`
  (`studio_renderer.py:1476`, `astra_v2/unified_story_engine.py:207`)
  and `_apply_story_camera(im, s, u, duration)`
  (`studio_renderer.py:1501`) both restart from the beat-local clock,
  so camera zoom progress and actor pose snap back at each boundary.
  `_micro_scene_direction` (`studio_renderer.py:1273-1283`) returns
  the shot unchanged for non-news genres, so fiction has no
  within-beat camera/layout changes either.
- `studio_renderer.py:36,2153` — encoding is one rawvideo pipe at
  1080x1920@30; there are no per-beat segment clips to `xfade`
  between, and blending whole `render_frame` output would crossfade
  burned-in captions/headlines too.

## What was added

`astra_v2/transition_planner.py` — pure, deterministic, no I/O:

- `plan_transition(prev, nxt, fps=30, enabled=False)` → frozen
  `TransitionPlan(kind, duration_frames, easing, fps, reason)` with
  kind in `cut|fade|slide|zoom|dissolve`. Inputs are existing beat
  metadata: `story_environment`/`scene_location`, `mood`/`emotion`,
  `director_energy`/`intensity`, `director_role`/`story_beat`,
  `time_skip`, `duration` or `start`/`end`.
- Rules (first match wins): major time skip → 15f fade; minor skip →
  12f dissolve; location change → 12f dissolve (9f slide if next
  intensity ≥ 0.85); calm↔tense mood contrast → 10f zoom; intensity
  spike ≥ 0.35 → action hard cut; calm resolution/outlook → 12f fade;
  same location → 6f dissolve (softens pose/camera reset); otherwise
  hard cut. Durations scale with fps and are capped at a third of
  either beat; under 3 frames falls back to cut.
- **Opt-in**: default `enabled=False` / `ASTRA_FICTION_TRANSITIONS`
  unset ⇒ every plan is today's hard cut. Any invalid input (non-dict
  beat, NaN/out-of-range intensity, bad fps) also falls back to cut;
  the planner never raises into a render path.
- Adapter: `xfade_filter(plan, offset)` emits one ffmpeg `xfade`
  string (fade→`fadeblack`, slide→`slideleft`, zoom→`zoomin`,
  dissolve→`dissolve`; cut→`None`). `build_xfade_chain(durations,
  plans)` builds a full `[0:v]…[vout]` filtergraph with
  overlap-corrected offsets; cuts use a one-frame fade because a
  zero-duration xfade truncates the stream in ffmpeg (verified by
  test). `blend_alpha`/`apply_easing` serve a future PIL-stage blend;
  note xfade has no easing parameter and uses its own curve.
- Seam: `annotate_plan(beats, enabled=...)` returns beat copies;
  disabled ⇒ unchanged contract, enabled ⇒ `transition_in` metadata
  on beats 2..n, inputs never mutated.

## Wiring status / next step

Not wired into `studio_renderer` — deliberately. Safe options, either
needs visual QA before enabling:

1. Segment-render each beat to a clip (same 1080x1920@30/timebase,
   which xfade requires) and join with `build_xfade_chain`; audio and
   caption timing must be re-based for the overlap shortening.
2. Blend only the pre-caption visual stage inside `render_frame` for
   the first `duration_frames` of a beat using `blend_alpha`, keeping
   captions/headline pixel-stable, then re-run
   `fiction_visual_guard` on blended frames (dissolves must not trip
   the edge-flash rejection).

Risks: overlap shortens total duration (affects narration/caption
sync in option 1); dissolves over pose resets can ghost characters;
slide/zoom move the whole frame including background. All are why the
flag defaults off.
