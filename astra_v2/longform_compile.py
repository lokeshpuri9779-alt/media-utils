"""Long-form compile planner — the watch-hours / RPM hedge, kept separate.

Shorts are the reach engine; long-form is the income hedge (55% revenue
share vs 45% in the Shorts pool, Shorts RPM measured at 3-14% of long-form,
and the 4,000 watch-hours YPP route hedges the Shorts-views route).
This module only *plans* a compile: episode selection, chapter markers,
title/description, retention structure and a QA profile. It never renders,
never publishes, and every plan carries ``publisher_eligible: False`` and
``approval_required: True`` — long-form stays a separate pipeline with
signed approval until validated (roadmap C3/C4).

Reused-content guard: a compile of own Shorts must add significant original
value. Every selected episode therefore requires a new bridge segment
(fresh narration/commentary recorded for the compile), and the plan fails
closed without one. Bare re-uploads stitched together are rejected.
"""
from __future__ import annotations

import hashlib
import json

# 16:9 decision: long-form is watched on TV/desktop/tablet, mid-roll ads
# need >8 min, and the existing longform.py explainer is already 1920x1080.
# Vertical 9:16 "long" uploads are classified with Shorts behaviour and
# lose the watch-hours/RPM advantage, so 9:16 is rejected for this lane.
# Vertical Shorts scenes are reframed into 16:9 with blurred pillarbox +
# chapter card, never stretched.
LONGFORM_PROFILE = {
    "name": "longform_1920x1080_30fps_8_12min_v1",
    "width": 1920, "height": 1080, "fps": 30.0, "fps_tolerance": 0.01,
    "min_duration_seconds": 480.0, "max_duration_seconds": 720.0,
    "video_codec": "h264", "pixel_format": "yuv420p", "audio_codec": "aac",
    "loudness_min_lufs": -16.0, "loudness_max_lufs": -12.0,
    "true_peak_max_dbtp": -1.0,
}

FORMATS = {
    "banyan_season_compile": {"target_s": 600, "min_episodes": 8,
                              "job": "watch hours + subscriber binge"},
    "story_anthology": {"target_s": 540, "min_episodes": 6,
                        "job": "catalogue watch time"},
    "whatif_deep_dive": {"target_s": 600, "min_episodes": 3,
                         "job": "search + suggested, higher RPM geography"},
}
RETIRED_LANES = {"money", "trending"}
INTRO_S = 20.0          # hook + promise, no branding open
OUTRO_S = 25.0          # finale payoff echo + next-video loop
BRIDGE_S = 12.0         # new narration between episodes (original value)
MAX_INTERRUPT_GAP_S = 90.0   # pattern interrupt at least this often


class LongformPlanError(RuntimeError):
    pass


def _fmt_ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def validate_episode(ep: dict) -> list[str]:
    issues = []
    for key in ("content_id", "title", "duration_s"):
        if not ep.get(key):
            issues.append(f"missing_{key}")
    if ep.get("lane") in RETIRED_LANES:
        issues.append("retired_lane")
    if not ep.get("bridge_script"):
        issues.append("missing_bridge_original_value")
    if not ep.get("rights_attested"):
        issues.append("rights_not_attested")
    d = ep.get("duration_s") or 0
    if not (20 <= d <= 180):
        issues.append("episode_duration_out_of_range")
    return issues


def select_episodes(episodes, fmt="banyan_season_compile",
                    target_s=None):
    """Deterministic selection; fail closed on any invalid candidate used."""
    if fmt not in FORMATS:
        raise LongformPlanError(f"unknown_format:{fmt}")
    spec = FORMATS[fmt]
    target = target_s or spec["target_s"]
    seen, pool = set(), []
    for ep in episodes:
        cid = ep.get("content_id")
        if cid in seen:
            continue
        seen.add(cid)
        if validate_episode(ep):
            continue
        pool.append(ep)
    # Season order first (ep number), then proven retention (views desc).
    pool.sort(key=lambda e: (e.get("ep") is None, e.get("ep") or 0,
                             -(e.get("views") or 0), e["content_id"]))
    chosen, total = [], INTRO_S + OUTRO_S
    last_setting = None
    for ep in pool:
        add = ep["duration_s"] + BRIDGE_S
        if chosen and total + add > LONGFORM_PROFILE["max_duration_seconds"]:
            continue
        if ep.get("setting") and ep["setting"] == last_setting and len(pool) > len(chosen) + 1:
            continue  # avoid adjacent same-setting monotony when alternatives exist
        chosen.append(ep)
        total += add
        last_setting = ep.get("setting")
        if total >= target and len(chosen) >= spec["min_episodes"]:
            break
    if len(chosen) < spec["min_episodes"]:
        raise LongformPlanError(
            f"insufficient_episodes:{len(chosen)}<{spec['min_episodes']}")
    if total < LONGFORM_PROFILE["min_duration_seconds"]:
        raise LongformPlanError(f"compile_too_short:{total:.0f}s")
    return chosen, total


def build_plan(episodes, fmt="banyan_season_compile", season_label="Season 1"):
    chosen, total = select_episodes(episodes, fmt)
    chapters = [{"start_s": 0.0, "label": "The wish that started it"}]
    t = INTRO_S
    segments = [{"kind": "intro_hook", "start_s": 0.0, "duration_s": INTRO_S,
                 "note": "frame-0 statement hook, promise, no logo open"}]
    for i, ep in enumerate(chosen):
        segments.append({"kind": "bridge", "start_s": t,
                         "duration_s": BRIDGE_S,
                         "script": ep["bridge_script"]})
        t += BRIDGE_S
        chapters.append({"start_s": t,
                         "label": ep.get("chapter_label") or ep["title"]})
        segments.append({"kind": "episode", "content_id": ep["content_id"],
                         "start_s": t, "duration_s": ep["duration_s"],
                         "reframe": "pillarbox_blur_16x9"})
        t += ep["duration_s"]
    chapters.append({"start_s": t, "label": "The forwards wish"})
    segments.append({"kind": "outro", "start_s": t, "duration_s": OUTRO_S,
                     "note": "payoff echo, comment prompt, next compile loop"})
    # Retention structure: interrupt = chapter/bridge boundary.
    starts = [s["start_s"] for s in segments] + [total]
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    if gaps and max(gaps) > MAX_INTERRUPT_GAP_S:
        raise LongformPlanError(f"interrupt_gap_too_wide:{max(gaps):.0f}s")
    if len(chapters) < 3 or chapters[0]["start_s"] != 0.0:
        raise LongformPlanError("chapter_rules_violated")
    title = (f"The Backwards Banyan {season_label} — "
             f"{len(chosen)} Wishes That Came True Backwards")
    chapter_lines = [f"{_fmt_ts(c['start_s'])} {c['label']}" for c in chapters]
    description = (
        "Every wish comes true — backwards. The full season in one sitting, "
        "with new narration between every wish.\n\n"
        + "\n".join(chapter_lines)
        + "\n\nWhich backwards wish was best? Tell us in the comments.\n"
          "Original stories, animation and music; synthetic narration. "
          "New bridge narration recorded for this compile.\n"
          "Subscribe for Season 2.")
    plan = {
        "format": fmt, "season_label": season_label,
        "episode_ids": [e["content_id"] for e in chosen],
        "duration_s": round(total, 1),
        "segments": segments, "chapters": chapters,
        "chapter_lines": chapter_lines,
        "title": title, "description": description,
        "qa_profile": LONGFORM_PROFILE["name"],
        "publisher_eligible": False, "approval_required": True,
        "original_value": "new bridge narration + chapter structure + "
                          "season arc payoff; not a bare re-upload",
    }
    plan["plan_id"] = hashlib.sha256(
        json.dumps(plan, sort_keys=True).encode()).hexdigest()[:16]
    return plan


def validate_measured_longform(measured: dict) -> dict:
    """Fail-closed QA verdict for a rendered compile (measured = probe dict)."""
    spec, failures = LONGFORM_PROFILE, []

    def require(cond, name):
        if not cond:
            failures.append(name)

    require(measured.get("width") == spec["width"], "width")
    require(measured.get("height") == spec["height"], "height")
    require(abs((measured.get("fps") or 0) - spec["fps"])
            <= spec["fps_tolerance"], "fps")
    d = measured.get("duration_seconds") or 0
    require(spec["min_duration_seconds"] <= d
            <= spec["max_duration_seconds"], "duration")
    require(measured.get("video_codec") == spec["video_codec"], "video_codec")
    require(measured.get("audio_codec") == spec["audio_codec"], "audio_codec")
    lufs = measured.get("integrated_lufs")
    require(lufs is not None
            and spec["loudness_min_lufs"] <= lufs <= spec["loudness_max_lufs"],
            "loudness")
    tp = measured.get("true_peak_dbtp")
    require(tp is not None and tp <= spec["true_peak_max_dbtp"], "true_peak")
    return {"profile": spec["name"], "pass": not failures,
            "failures": failures, "publisher_eligible": False}


def banyan_season_episodes():
    """Season 1 compile candidates from the authored Banyan arc."""
    from astra_v2.backwards_banyan import SEASON_1
    eps = []
    for e in SEASON_1:
        eps.append({
            "content_id": f"banyan-s1e{e['ep']:02d}",
            "ep": e["ep"], "title": f"{e['wisher']} wished for {e['wish']}",
            "chapter_label": f"Ep {e['ep']}: {e['wish'].capitalize()}",
            "duration_s": 45.0, "setting": e["setting"], "lane": "story",
            "rights_attested": True,
            "bridge_script": (f"Dadi remembers: {e['proverb']} "
                              f"Watch what the banyan did instead."),
        })
    return eps


if __name__ == "__main__":
    print(json.dumps(build_plan(banyan_season_episodes()), indent=2))
