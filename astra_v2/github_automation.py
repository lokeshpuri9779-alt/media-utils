"""GitHub Actions automation planning/gates for the new Astra lanes.

Everything here is pure, deterministic and fail-closed.  The workflows in
.github/workflows/astra-*.yml call this module so that scheduling, review
packages and merge gates are testable without a runner.

Hard rules encoded here (never relaxed by automation):
* No workflow output is publisher-eligible.  Render/plan jobs produce
  *review packages* only; publishing stays behind the existing signed
  authorisation + quota + copyright + originality chain.
* CI gate evaluation never merges anything; it only reports whether the
  owner-approved merge-when-green condition is met.
* Money/trending lanes stay retired; factual lanes need source checks.
"""
from __future__ import annotations

import argparse
import json
from datetime import date

# IST (UTC+5:30) prime/render slots -> GitHub cron (UTC).
# India prime publish windows: 16:00-18:00 and 19:00-21:00 IST.
SCHEDULE = (
    # workflow, cron_utc, ist, purpose
    ("astra-banyan-episode-render", "30 2 * * 1,3,5", "08:00 Mon/Wed/Fri",
     "Banyan episode render -> review package before evening prime"),
    ("astra-portfolio-nine-lane-plan", "30 0 * * *", "06:00 daily",
     "Portfolio + nine-lane day plan + supply decision"),
    ("astra-parallel-caption-batch", "30 1 * * *", "07:00 daily",
     "Nine-lane planned rotation slice 1 (existing)"),
    ("astra-parallel-caption-batch", "30 7 * * *", "13:00 daily",
     "Nine-lane planned rotation slice 2 (existing)"),
    ("astra-parallel-caption-batch", "30 10 * * *", "16:00 daily",
     "Nine-lane planned rotation slice 3 (existing)"),
    ("astra-v2-longform", "35 1 * * *", "07:05 daily",
     "Long-form preload render (existing chain)"),
    ("astra-v2-longform", "35 13 * * *", "19:05 daily",
     "Long-form preload render, evening slot (existing chain)"),
    ("astra-longform-compile-plan", "30 3 * * 5", "09:00 Fri",
     "Weekly Banyan season compile plan -> review package"),
    ("astra-analytics-feedback", "45 18 * * *", "00:15 IST next day",
     "Analytics feedback summary + YPP pace (verified numbers only)"),
    ("astra-supply-replenishment", "0 4 * * *", "09:30 daily",
     "Story supply health; author batch request when below low-water"),
)

RETIRED_LANES = ("money", "trending")
SUPPLY_LOW_WATER = 14
SUPPLY_CRITICAL = 4
SUPPLY_TARGET_BUFFER = 30

GATES = ("media_qa", "originality", "copyright_attestation",
         "packaging_qa", "signed_authorisation", "quota")


def schedule_table() -> list[dict]:
    return [{"workflow": w, "cron_utc": c, "ist": i, "purpose": p}
            for w, c, i, p in SCHEDULE]


def review_manifest(kind: str, title: str, artifacts: list[str],
                    gates: dict | None = None, extra: dict | None = None) -> dict:
    """Fail-closed review package manifest. Never publisher-eligible."""
    gates = dict(gates or {})
    unknown = set(gates) - set(GATES)
    if unknown:
        raise ValueError(f"unknown gates: {sorted(unknown)}")
    state = {g: bool(gates.get(g, False)) for g in GATES}
    return {
        "schema": "astra.review_package.v1",
        "kind": kind,
        "title": title,
        "artifacts": list(artifacts),
        "gates": state,
        "gates_passed": [g for g, ok in state.items() if ok],
        "gates_pending": [g for g, ok in state.items() if not ok],
        "approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "review_required": True,
        "next_step": "signed authorisation chain (independent review -> "
                     "editorial -> AV QA -> production approval -> "
                     "release + single-upload authorisation)",
        **(extra or {}),
    }


def banyan_package_plan(episode_index: int = 0) -> dict:
    """Plan one Banyan episode review package (pilot = index 0)."""
    from astra_v2.backwards_banyan import PILOT, SEASON_1, pilot_captions, \
        validate_episode
    from astra_v2.thumbnail_system import Packaging, packaging_qa, \
        thumbnail_variants

    if episode_index == 0:
        ep, captions = PILOT, pilot_captions()
        title = "He Wished for Gold Coins | Backwards Banyan Part 1"
        thumb_text, hook = "GOLD TURNED TO LEAVES", \
            "This tree grants wishes backwards. He wished for gold."
        payoff = "The gold coins turned into leaves under his wing."
    else:
        if not 1 <= episode_index <= len(SEASON_1):
            raise ValueError("episode_index out of season range")
        wish = SEASON_1[episode_index - 1]
        ep = {"title": str(wish.get("title", f"Wish {episode_index}"))}
        captions = []
        title = f"{ep['title']} | Backwards Banyan Part {episode_index + 1}"
        thumb_text, hook, payoff = "WISHED BACKWARDS", \
            "Every wish comes true backwards.", "The wish came true backwards."
    validation = validate_episode(PILOT) if episode_index == 0 else {}
    variants = thumbnail_variants(thumb_text, character="kalu",
                                  fmt="shorts", seed=f"banyan-{episode_index}")
    pkg = Packaging(title=title, thumbnail_text=thumb_text, hook=hook,
                    payoff=payoff)
    qa = packaging_qa(pkg)
    return review_manifest(
        kind="banyan_episode", title=title,
        artifacts=["episode.mp4", "captions.srt", "thumbnail_A.png",
                   "thumbnail_B.png", "thumbnail_C.png", "media_qa.json",
                   "originality.json", "review_manifest.json"],
        gates={"packaging_qa": bool(qa.get("pass", qa.get("passed", False)))},
        extra={"episode_index": episode_index,
               "captions": len(captions),
               "episode_validation": validation,
               "thumbnail_variants": [{k: v for k, v in x.items() if k != "image"} for x in variants],
               "packaging_qa": qa,
               "voice": "kokoro af_heart on runner (fail-closed, "
                        "no placeholder in production render)",
               "palette": "v2 complementary dark grounds + halo",
               "loudness_target": "-14 LUFS / -1.5 dBTP / 48kHz"})


def day_plan(seed: str | None = None, uploads: int = 7) -> dict:
    """Combined portfolio + nine-lane plan for one day."""
    from astra_v2.content_portfolio import plan_week, validate_week
    from astra_v2.nine_lane_planner import matrix_for_run

    seed = seed or date.today().isoformat()
    week = plan_week(seed=seed, uploads=uploads)
    nine = [matrix_for_run(i, seed) for i in range(3)]
    lanes = [e["lane"] for m in nine for e in m.get("include", [])]
    retired = [l for l in lanes if l in RETIRED_LANES]
    return {
        "schema": "astra.day_plan.v1", "seed": seed,
        "portfolio_week": week,
        "portfolio_validation": validate_week(week, uploads=uploads),
        "nine_lane_slices": nine,
        "nine_lane_day": lanes,
        "retired_lanes_present": retired,
        "publisher_eligible": False,
        "ok": not retired,
    }


def supply_decision(remaining: int, eligible: int | None = None) -> dict:
    """Decide replenishment action from verified remaining supply."""
    if remaining < 0:
        raise ValueError("remaining must be >= 0")
    if remaining <= SUPPLY_CRITICAL:
        action, urgency = "author_batch_now", "critical"
    elif remaining < SUPPLY_LOW_WATER:
        action, urgency = "author_batch", "low_water"
    elif remaining < SUPPLY_TARGET_BUFFER:
        action, urgency = "top_up_when_idle", "below_target"
    else:
        action, urgency = "none", "healthy"
    return {"remaining": remaining, "eligible": eligible,
            "low_water": SUPPLY_LOW_WATER, "critical": SUPPLY_CRITICAL,
            "target_buffer": SUPPLY_TARGET_BUFFER,
            "action": action, "urgency": urgency,
            "author_batch_size": 24 if action.startswith("author") else 0,
            "publisher_eligible": False}


def analytics_summary(state: dict) -> dict:
    """Summarise analytics state; pace only from verified numbers."""
    a = (state or {}).get("analytics_state") or {}
    subs = (state or {}).get("subscribers")
    views90 = (state or {}).get("shorts_views_90d")
    verified = isinstance(subs, (int, float)) and isinstance(views90, (int, float))
    out = {"status": a.get("status", "unknown"),
           "checked_at": a.get("checked_at"),
           "queries_attempted": a.get("queries_attempted"),
           "queries_succeeded": a.get("queries_succeeded"),
           "dominant_failure_class": a.get("dominant_failure_class"),
           "scope_hint": a.get("scope_hint"),
           "verified_numbers": verified,
           "ypp_pace": None}
    if verified:
        out["ypp_pace"] = {
            "subscribers": subs, "shorts_views_90d": views90,
            "subs_needed": max(0, 1000 - subs),
            "views_needed_jan_bar": max(0, 10_000_000 - views90),
            "views_needed_feb_bar": max(0, 20_000_000 - views90),
            "avg_views_per_day_90d": round(views90 / 90, 1)}
    return out


def longform_plan() -> dict:
    from astra_v2.longform_compile import banyan_season_episodes, build_plan
    plan = build_plan(banyan_season_episodes())
    return review_manifest(
        kind="longform_compile", title=plan.get("title", "Banyan Season Compile"),
        artifacts=["compile_plan.json", "chapters.txt", "thumbnail_long.png"],
        extra={"plan": plan})


def ci_gate(check_runs: list[dict]) -> dict:
    """Owner-approved merge-when-green evaluation. Reports, never merges."""
    total = len(check_runs)
    failed = [r.get("name") for r in check_runs
              if r.get("conclusion") in ("failure", "timed_out", "cancelled")]
    pending = [r.get("name") for r in check_runs
               if r.get("status") != "completed"]
    passed = [r.get("name") for r in check_runs
              if r.get("conclusion") in ("success", "skipped", "neutral")]
    return {"total": total, "passed": len(passed), "failed": failed,
            "pending": pending,
            "merge_ready": total > 0 and not failed and not pending,
            "auto_merge": False,
            "note": "merge only per owner approval when merge_ready"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="github_automation")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schedule")
    b = sub.add_parser("banyan-package"); b.add_argument("--episode", type=int, default=0)
    d = sub.add_parser("day-plan"); d.add_argument("--seed"); d.add_argument("--uploads", type=int, default=7)
    s = sub.add_parser("supply-decision"); s.add_argument("--remaining", type=int, required=True)
    a = sub.add_parser("analytics-summary"); a.add_argument("--state-json", required=True)
    sub.add_parser("longform-plan")
    c = sub.add_parser("ci-gate"); c.add_argument("--checks-json", required=True)
    args = p.parse_args(argv)
    if args.cmd == "schedule":
        out = schedule_table()
    elif args.cmd == "banyan-package":
        out = banyan_package_plan(args.episode)
    elif args.cmd == "day-plan":
        out = day_plan(args.seed, args.uploads)
    elif args.cmd == "supply-decision":
        out = supply_decision(args.remaining)
    elif args.cmd == "analytics-summary":
        with open(args.state_json) as fh:
            out = analytics_summary(json.load(fh))
    elif args.cmd == "longform-plan":
        out = longform_plan()
    else:
        with open(args.checks_json) as fh:
            data = json.load(fh)
        out = ci_gate(data.get("check_runs", data if isinstance(data, list) else []))
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
