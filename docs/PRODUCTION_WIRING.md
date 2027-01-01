# Production wiring (opt-in)

Flags (all default off; off = byte-identical production output, verified
against pre-wiring renderer hashes):

- `ASTRA_ANIMATION=1` — animation_engine camera/parallax/particles on the
  pre-caption visual stage in `studio_renderer.render_frame` (after
  `_apply_story_camera`, before typography/captions).
- `ASTRA_VARIETY=1` — variety style grade per shot (deterministic plan
  from content identity; anti-repeat once history fields accumulate).
- `ASTRA_PORTFOLIO=1` — autonomy selection seam in
  `astra_v2/creative.make_candidate`: stable reorder toward next
  content-portfolio pillar slot; never excludes/approves candidates.
- `ASTRA_BANYAN=1` — Backwards Banyan identity lane (existing module).

History: style/style_pack/format/creative_format/pillar/hook_type/
ending/camera_move now flow creative CONTENT_META -> publisher pending
-> published state -> verified story history (present-only, additive),
so variety/portfolio anti-repeat windows work in production.

Acting/lip-flap seam: `production_wiring.apply_acting` for sprite paste
sites (mouth_box + narration envelope). Parallax:
`split_parallax_layers` cached band split (hash-keyed, max 8 entries).

Safeguards unchanged: quota/copyright/approvals untouched, planning and
animation grant no publishing eligibility. Enable one flag at a time on
runners with visual QA + viewed-vs-swiped measurement.
