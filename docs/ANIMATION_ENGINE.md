# Animation Engine — best-animation upgrade for the Astra renderer

`astra_v2/animation_engine.py` · opt-in `ASTRA_ANIMATION=1` · PIL + numpy ·
deterministic · ₹0 procedural, no assets/network/paid APIs.
Proof: `benchmarks/animation_engine_synthetic.py` (synthetic only — **not**
a production video). Tests: `tests/test_animation_engine.py` (37 tests).

## Audit: where Astra animation stands vs top Shorts grammar

Verified on base `2c9a415`:

| Grammar element (top Shorts) | Astra today | This engine |
|---|---|---|
| Camera moves per beat (push/pan/orbit/whip…) | `pillow_scene_motion`: one tiny zoom, strength 0.012, same 7 s cycle every beat, off by default. Fiction: `_apply_story_camera` zoom 1.008→1.045, stage-only | 10 moves (variety.py vocabulary) + keyframed paths, rotation-lite ≤3°, zoom ≤1.35, all bounded/edge-safe |
| Parallax depth | none (single flat composite) | depth layers 0–1, near moves more, clamp/wrap edge-safe |
| Character acting (anticipation, recoil, squash) | `motion_curves.limb_pose` offsets only | 8 acting beats, squash-stretch (volume-preserving), head-turn fake, expression-swap timing |
| Lip-sync | none | amplitude envelope → mouth openness (dead-zone + soft knee), generic sprite + mouth-box API |
| Ambient life (leaves, rain, glow) | none | 5 seeded particle systems, analytic in *t*, hard cap 240 |
| Transitions | `transition_planner` plans kinds, unwired | PIL blends for the same kinds (cut/fade/slide/zoom/dissolve), exact endpoints |
| Speed ramps (slow-mo reveal, escalation) | none | `time_warp`: slowmo_reveal / fast_escalation / hold_then_rush |
| Easing | smoothstep only | in/out/in-out, back (anticipation + overshoot), elastic-lite, bounce |
| Frame-rate strategy | fixed 30 | fps planner: 30 + motion-blur-lite default, 60 only with budget headroom |

The gap that matters for retention is not resolution or fps — it is that
every beat currently reads as a still with a slow push. Measured on the
synthetic proof (below), the tiny-zoom "before" produces only **18 distinct
frames out of 90** (zoom quantises to identical pixels); the engine
produces **90/90** with **5.3×** the mean inter-frame motion.

## API (all pure functions of their inputs; same inputs → same pixels)

```python
from astra_v2 import animation_engine as ae

ae.enabled()                                  # ASTRA_ANIMATION == "1"
ae.ease("ease_out_back", t)                   # easing library (EASINGS)
ae.squash_stretch(sprite, amount)             # sx*sy == 1
ae.camera_at("push_in", progress, seed=…)     # -> Camera(x, y, zoom, rotation)
ae.sample_camera_path([ae.Keyframe(t, cam, easing), …], t)
ae.apply_camera(frame, camera)                # edge-safe crop/zoom/rotate
ae.time_warp(progress, "slowmo_reveal")
ae.Layer(image, depth=0.55, offset=(-60, -60), wrap=False)
ae.composite_parallax(size, layers, camera)   # far→near, cropped composite
ae.acting_pose("recoil", t, duration=…, envelope=amps)  # -> Pose
ae.mouth_openness(envelope, t)                # scalar | sequence | callable
ae.paste_sprite(canvas, sprite, centre, pose, mouth_box=(x0, y0, x1, y1))
ae.ParticleSystem("leaves"|"rain"|"dust"|"sparkles"|"diya_flicker",
                  size, count=…, seed=…, anchors=[(x, y), …]).draw(frame, t)
ae.blend_transition(a, b, progress, kind)     # transition_planner kinds
ae.plan_fps(duration_s, encode_budget_s=…)    # -> FpsPlan + cost estimate
ae.motion_blur_lite([f_prev, f, f_next])
ae.animate_frame(frame, t, duration=…, move=…, particles=[…])  # the seam
```

Vocabulary is aligned, not invented: camera moves / acting beats /
expressions match `variety.py` (`push_in, pull_back, pan_left, pan_right,
parallax_drift, shake_reveal, whip_cliffhanger, orbit_arc, crane_up,
static_hold`; `idle_bob, gesture_point, head_turn, expression_swap,
step_forward, recoil, look_to_camera, prop_lift`), transition kinds match
`transition_planner.KINDS`, with short aliases (`push`, `pan`, `whip`, …).

## Wiring (exact seam, pre-caption stage — not done in this change)

Nothing in production calls this module yet, by design. The seam is the
same place `_apply_story_camera` already runs in
`studio_renderer.render_frame` (root `studio_renderer.py`, ~line 1537):
after the visual stage is drawn (`draw_story_frame` / `draw_visual` /
cached-media composite), **before** `d = ImageDraw.Draw(im)` starts
headline/caption typography — so captions stay pixel-stable and never get
blended, zoomed or particle-covered:

```python
    if genre == 'fiction':
        im = _apply_story_camera(im, s, u, float(s['end']) - float(s['start']))
    # NEW (opt-in; identity unless ASTRA_ANIMATION=1):
    from astra_v2.animation_engine import animate_frame, ParticleSystem
    im = animate_frame(im, u, duration=float(s['end']) - float(s['start']),
                       move=s.get('camera_move', 'push_in'),
                       seed=s.get('story_visual_seed', 0),
                       particles=_beat_particles(s))   # cached per beat
    d = ImageDraw.Draw(im)   # captions/headline drawn after, untouched
```

Richer wiring, in order of value:

1. **Camera + particles** via `animate_frame` (above) — zero art changes.
2. **Parallax**: split `background()`/scene art into 2–4 `Layer`s with
   overscan (≥ +60 px each side at 540 wide, +120 at 1080) and composite
   with `composite_parallax` instead of the flat paste. Layers must be
   built once per beat and cached, never per frame.
3. **Acting + lip-flap**: where `unified_story_engine.draw_story_frame`
   pastes a character sprite, wrap with `acting_pose(beat, u, …)` +
   `paste_sprite(…, mouth_box=…)`, feeding the narration amplitude
   envelope (RMS per 1/30 s from the existing TTS wav) to
   `mouth_openness`. Expression names come from the beat plan.
4. **Transitions**: during the first `duration_frames` of a beat, blend
   the pre-caption stage with the previous beat's last pre-caption frame
   via `blend_transition(…, kind=plan.kind)` using `transition_planner`'s
   plan (its own docstring already specifies this seam), then re-run
   `fiction_visual_guard` QA on blended frames before enabling.
5. **FPS**: call `plan_fps(total_duration, encode_budget_s=…)` in
   `render_short` to pick fps + motion-blur-lite; sample sub-frames at
   `t ± dt/2` only when `motion_blur_lite` is on and the move is fast
   (whip/shake), not for every frame.

Safety properties of the seam: disabled ⇒ returns the *identical* frame
object (tested); any exception inside `animate_frame` falls back to the
untouched frame, mirroring `pillow_scene_motion.render_scene_frame` —
never a canned scene, never a broken render.

## Flags

| Flag | Default | Effect |
|---|---|---|
| `ASTRA_ANIMATION=1` | off | enables `animate_frame` (camera + particles) |
| `ASTRA_STUDIO_PILLOW_MOTION=1` | off | existing tiny zoom (unchanged) |
| `ASTRA_FICTION_TRANSITIONS=1` | off | existing transition planner (unchanged) |

## Perf budget (2-vCPU GitHub runner) and fps strategy

Measured synthetic proof, 540×960, 90 frames, this VM (4 vCPU):
**~20–23 ms/frame** full-scene render (4 parallax layers + 2 posed
sprites + lip-flap + 3 particle systems), p95 ~22–29 ms; encode 1.4 s.
Note the "before" path measures similarly (~24 ms) because the benchmark
rebuilds the static composite every frame; in production the animation
*increment* over an already-drawn frame is the camera crop + particles
only. Extrapolating area (1080×1920 = 4× pixels, draw costs sub-linear):
**~80–90 ms/frame** full-scene at 1080×1920, i.e. ~2.2–2.7 min of
animation-stage render for a 55 s/30 fps Short on this VM, more on a
2-vCPU runner — affordable inside Actions limits, but it is the budget
driver, which is why:

- **30 fps is the default** (matches the volume+retention format
  decision); `plan_fps(55)` → 30 fps + motion-blur-lite, est. ~114 s
  render+encode for the animation stage.
- **60 fps only** when the whole render+encode fits ≤55 % of the encode
  budget *and* the clip is ≤20 s (hooks/teasers), never for full Shorts.
- Motion-blur-lite (3 sub-frame blend, +60 % render on affected frames)
  at 30 fps reads smoother than bare 30 on whip/shake moves for a
  fraction of 60 fps cost. Apply selectively, not blanket.
- Hard bounds keep worst cases predictable: ≤240 particles/system,
  rotation ≤3°, zoom ≤1.35, layers cropped to the visible rect before
  alpha-compositing, BILINEAR (not LANCZOS) resampling in the hot path.
- Particle positions are analytic in *t* and every function is pure, so
  parallel frame rendering (`parallel_frame_renderer`) stays safe and
  frames are reproducible standalone.

## Synthetic proof (run 2027-01-01)

`python3 benchmarks/animation_engine_synthetic.py` — procedural
Banyan-ish scene (dusk gradient, two banyan silhouette layers, crow
sprite, Dadi figure, diyas, leaves/dust), zero external assets, 3 s at
540×960/30 fps, before = static + tiny zoom, after = full engine
(keyframed push→orbit camera, slowmo warp, crow idle→gesture→head-turn,
Dadi lip-flap, particles). Outputs in
`~/workspace/goals/astra-video-engine-audit-and-improvements/files/animation-proof/`:

| Metric | Before | After |
|---|---|---|
| Mean abs frame diff | 0.124 | **0.655 (5.3×)** |
| Distinct frame hashes / 90 | 18 | **90** |
| Render ms/frame (mean) | 24.4 | 23.3 |
| Clip size | 84 KB | 237 KB |
| First / mid / last hash | `7a82bcc0…` / `05e047aa…` / `fd4bb308…` | `9f0c732b…` / `c14fc980…` / `2ad2ee97…` |

Deterministic re-render hash match: **true**. This is a synthetic proof
of motion grammar and cost — not a production video, and the simple
procedural sprites are stand-ins for real scene art.

## Limits

- Sprites are transformed, not re-drawn: no limb articulation beyond
  `motion_curves.limb_pose`, head-turn is scale-x foreshortening, mouth
  is a drawn patch (needs a mouth box per character rig).
- Parallax needs overscanned layer art; flat full-frame artwork can only
  use camera + particles until scene art is split into layers.
- Dissolve is a per-pixel threshold (numpy, full-frame) — use sparingly
  at 1080×1920; fade/slide/zoom are cheaper.
- No audio analysis: the caller supplies the amplitude envelope.
- Rotation-lite corners rely on zoom overscan; at zoom 1.0 with rotation
  the corners would show the rotate fill — `camera_at` never produces
  that combination, hand-built `Camera`s should keep zoom ≥1.05 if
  rotating.
