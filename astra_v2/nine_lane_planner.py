"""Evidence-weighted scoring and rotation for the caption topic lanes.

Owner decision 2027-01-01: the 90-starts/day equal nine-lane fan-out is cut
to planned rotation slots (3 runs/day x 3 lanes = 9 review packages/day,
timed ahead of India prime slots), and money/trending lanes are retired
from rotation (profiles/code kept dormant, daily_cap 0). Equal fan-out was
the monotony engine Lokesh flagged: quiz-template lanes decay fastest under
repetition, while what-if, mystery and visual science/facts carry the
highest proven ceilings.

This module is planning/scoring only. It never publishes, never grants
approval, and its supply feed keeps every candidate review-required behind
the existing signed-authorisation chain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass

NINE_LANES = (
    "brain_puzzle", "science_explained", "india_gk", "money_business",
    "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
)
# Retired by owner decision 2027-01-01: policy/factuality risk, low ceiling.
# Code paths stay dormant; rotation and supply exclude them by default.
RETIRED_LANES = ("money_business", "trending_topics")
ACTIVE_LANES = tuple(l for l in NINE_LANES if l not in RETIRED_LANES)

# Planned schedule: 3 runs/day x 3 lanes, ahead of India prime publish
# windows (16:00-18:00, 19:00-21:00 IST) with render/review headroom.
SCHEDULE_IST = ("07:00", "13:00", "16:00")
SLOTS_PER_RUN = 3
DAILY_PLANNED_PACKAGES = len(SCHEDULE_IST) * SLOTS_PER_RUN
_SEED_SUFFIX = {"brain_puzzle": "11", "science_explained": "23",
                "india_gk": "37", "money_business": "49", "mystery": "61",
                "geography_gk": "73", "psychology": "83", "what_if": "97",
                "trending_topics": "109"}

# weight: relative share of planned slots (evidence-ranked, not equal).
# daily_cap: max planned slots/day before the lane is rested (template decay).
# factual: claims need source verification before any approval.
@dataclass(frozen=True)
class LaneProfile:
    weight: float
    daily_cap: int
    factual: bool
    quiz_template: bool
    target_seconds: tuple[int, int]
    variety_format: str
    rationale: str

LANE_PROFILES: dict[str, LaneProfile] = {
    "what_if": LaneProfile(1.6, 4, False, False, (38, 50), "what_if",
        "Highest proven ceiling (171M single Short); escalating consequence chain."),
    "mystery": LaneProfile(1.5, 4, False, False, (38, 50), "mystery",
        "Withheld-payoff story median far above all-Shorts; series-friendly."),
    "science_explained": LaneProfile(1.3, 3, True, False, (28, 40), "sounds_fake",
        "Facts ceiling in India is huge when visual question->payoff, not lecture."),
    "psychology": LaneProfile(1.1, 3, True, False, (28, 40), "sounds_fake",
        "190 small-channel breakouts in research sample; self-test hooks."),
    "geography_gk": LaneProfile(0.9, 2, True, True, (28, 40), "ranking",
        "Map visuals work; quiz framing decays, prefer map-mystery treatment."),
    "india_gk": LaneProfile(0.8, 2, True, True, (28, 40), "quiz_story",
        "India facts break out, but pure quiz template saturates; cap and vary."),
    "brain_puzzle": LaneProfile(0.7, 2, False, True, (28, 40), "quiz_story",
        "Guess mechanics aid comments/replay; template decay is the risk."),
    "money_business": LaneProfile(0.6, 0, True, False, (38, 50), "moral_twist",
        "RETIRED 2027-01-01 (owner decision): AI money-expert persona barred "
        "by inauthentic-content policy; weak Shorts medians. Dormant only."),
    "trending_topics": LaneProfile(0.5, 0, True, False, (28, 40), "sounds_fake",
        "RETIRED 2027-01-01 (owner decision): unverified trend claims are a "
        "factuality/policy risk. Dormant only."),
}

_STOP = {"the", "a", "an", "of", "to", "in", "is", "what", "why", "how",
         "and", "or", "that", "this", "with", "for", "on", "it", "you"}
_HOOK_PATTERNS = (
    ("question_open", re.compile(r"^\s*(what|why|how|which|who|when|where)\b", re.I)),
    ("imagine_open", re.compile(r"^\s*imagine\b", re.I)),
    ("number_open", re.compile(r"^\s*\d")),
    ("negation_open", re.compile(r"\b(never|no one|nobody|not)\b", re.I)),
    ("mystery_word", re.compile(r"\b(missing|vanish|silent|hidden|secret|mysterious|locked)\b", re.I)),
)

def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9']+", str(text).lower())
            if len(t) > 2 and t not in _STOP}

def hook_pattern(title: str, premise: str = "") -> str:
    text = f"{title} {premise}".strip()
    for name, rx in _HOOK_PATTERNS:
        if rx.search(text):
            return name
    return "statement_open"

def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0

def score_candidate(candidate: dict, history: list[dict] | None = None) -> dict:
    """Score one review candidate 0-100; monotony and factual risk penalised.

    History rows may carry lane/title/premise (story_history currently lacks
    lane — scoring degrades gracefully to title/premise similarity).
    """
    lane = candidate.get("lane")
    if lane not in LANE_PROFILES:
        raise ValueError(f"unknown nine-lane topic: {lane!r}")
    profile = LANE_PROFILES[lane]
    title = str(candidate.get("title") or "")
    premise = str(candidate.get("premise") or "")
    if not title.strip() or not premise.strip():
        raise ValueError("candidate requires title and premise")
    history = [h for h in (history or []) if isinstance(h, dict)]
    recent = history[-60:]

    score = 40.0 + 20.0 * (profile.weight / 1.6)  # evidence prior 47.5-60
    reasons: list[str] = [f"lane prior {profile.weight}"]

    cand_tokens = _tokens(f"{title} {premise}")
    max_sim = max((_jaccard(cand_tokens, _tokens(
        f"{h.get('title','')} {h.get('premise','')}")) for h in recent),
        default=0.0)
    if max_sim > 0.35:
        penalty = min(35.0, (max_sim - 0.35) * 80)
        score -= penalty
        reasons.append(f"topic similarity {max_sim:.2f} penalty {penalty:.0f}")

    pattern = hook_pattern(title, premise)
    same_pattern = sum(1 for h in recent[-12:]
                       if hook_pattern(str(h.get("title") or ""),
                                       str(h.get("premise") or "")) == pattern)
    if same_pattern >= 4:
        score -= 12
        reasons.append(f"hook pattern {pattern} repeated {same_pattern}/12")
    if pattern == "mystery_word":
        score -= 6
        reasons.append("overused mystery vocabulary (vanishing/silent/hidden)")

    same_lane = sum(1 for h in recent if h.get("lane") == lane)
    if same_lane >= profile.daily_cap * 3:
        score -= 10
        reasons.append(f"lane saturation {same_lane} recent")

    has_sources = bool(candidate.get("sources") or candidate.get("source_pack"))
    if profile.factual and not has_sources:
        score -= 15
        reasons.append("factual lane without source pack: unverified claims")
    if profile.quiz_template:
        score -= 5
        reasons.append("quiz-template decay discount")

    score = max(0.0, min(100.0, round(score, 1)))
    return {
        "lane": lane, "title": title, "score": score,
        "hook_pattern": pattern, "max_topic_similarity": round(max_sim, 3),
        "target_seconds": list(profile.target_seconds),
        "factual_verification_required": profile.factual,
        "reasons": reasons,
        "publisher_eligible": False, "review_required": True,
    }

def plan_rotation(slots: int, history: list[dict] | None = None,
                  *, seed: str = "nine-lane",
                  include_retired: bool = False) -> list[dict]:
    """Plan `slots` lane assignments: evidence-weighted, anti-repeat, capped.

    No lane repeats within the previous 2 slots; quiz-template lanes never
    take consecutive slots; daily caps rest saturated lanes. Deterministic
    for a given seed+history so plans are auditable.
    """
    if slots < 1:
        raise ValueError("slots >= 1")
    history = [h for h in (history or []) if isinstance(h, dict)]
    counts: dict[str, int] = {lane: 0 for lane in NINE_LANES}
    for h in history:
        if h.get("lane") in counts:
            counts[h["lane"]] += 1
    plan: list[dict] = []
    recent_lanes = [h.get("lane") for h in history if h.get("lane") in counts][-2:]
    for i in range(slots):
        banned = set(recent_lanes[-2:])
        best, best_key = None, None
        for lane in (NINE_LANES if include_retired else ACTIVE_LANES):
            profile = LANE_PROFILES[lane]
            if lane in banned:
                continue
            if plan and profile.quiz_template and \
                    LANE_PROFILES[plan[-1]["lane"]].quiz_template:
                continue
            planned_today = sum(1 for p in plan if p["lane"] == lane)
            if planned_today >= profile.daily_cap:
                continue
            jitter = int.from_bytes(hashlib.sha256(
                f"{seed}|{i}|{lane}".encode()).digest()[:4], "big") / 2**32
            # weight favoured, already-planned and historically saturated
            # lanes decay; jitter only breaks near-ties deterministically.
            key = profile.weight / (1 + planned_today) \
                / (1 + 0.05 * counts[lane]) + 0.05 * jitter
            if best_key is None or key > best_key:
                best, best_key = lane, key
        if best is None:  # caps exhausted: rest everything, restart caps
            plan.append({"slot": i, "lane": None, "rest": True,
                         "reason": "all lanes capped/banned; supply rests",
                         "publisher_eligible": False})
            recent_lanes.append(None)
            continue
        profile = LANE_PROFILES[best]
        entry = {
            "slot": i, "lane": best,
            "target_seconds": list(profile.target_seconds),
            "variety_format": profile.variety_format,
            "factual_verification_required": profile.factual,
            "rationale": profile.rationale,
            "publisher_eligible": False, "review_required": True,
        }
        entry["variety"] = _variety_seam(best, f"{seed}-slot-{i}", history + plan)
        plan.append(entry)
        recent_lanes.append(best)
    return plan

def _variety_seam(lane: str, content_id: str, history: list[dict]) -> dict:
    """Attach variety.py plan when available; lane format overrides its
    generic format pick so style/camera rotate but topic format stays true."""
    try:
        from astra_v2.variety import plan_variety
    except Exception:
        return {"format": LANE_PROFILES[lane].variety_format,
                "style": None, "seam": "variety.py not merged yet"}
    plan = plan_variety(content_id, history)
    return {"format": LANE_PROFILES[lane].variety_format,
            "style": plan.get("style"), "hook_type": plan.get("hook_type"),
            "ending": plan.get("ending"),
            "camera_moves": plan.get("camera_moves"),
            "seam": "astra_v2.variety.plan_variety"}

def supply_feed(candidates: list[dict],
                history: list[dict] | None = None,
                *, min_score: float = 55.0) -> dict:
    """Rank review packages into a supply feed for the publisher pool.

    Safety: only candidates explicitly marked review-only
    (approved/production_ready/published all False) are admitted; output
    stays review_required with publisher_eligible False — the signed
    authorisation chain is untouched and remains the only publish path.
    This relieves story-supply starvation by making the best nine-lane
    packages discoverable, not by bypassing any gate.
    """
    admitted, rejected = [], []
    seen_titles: set[str] = set()
    for cand in candidates:
        if not isinstance(cand, dict):
            rejected.append({"reason": "not an object"})
            continue
        if any(cand.get(flag) is not False
               for flag in ("approved", "production_ready", "published")):
            rejected.append({"title": cand.get("title"),
                             "reason": "review-only flags not explicitly false"})
            continue
        if cand.get("lane") in RETIRED_LANES:
            rejected.append({"title": cand.get("title"),
                             "reason": "retired lane (money/trending dropped 2027-01-01)"})
            continue
        title_key = " ".join(str(cand.get("title") or "").lower().split())
        if title_key in seen_titles:
            rejected.append({"title": cand.get("title"),
                             "reason": "duplicate title in feed"})
            continue
        seen_titles.add(title_key)
        try:
            scored = score_candidate(cand, history)
        except ValueError as exc:
            rejected.append({"title": cand.get("title"), "reason": str(exc)})
            continue
        if scored["score"] < min_score:
            rejected.append({"title": cand.get("title"),
                             "reason": f"score {scored['score']} < {min_score}"})
            continue
        admitted.append({**scored, "candidate": cand,
                         "supply_status": "review_package_ranked"})
    admitted.sort(key=lambda e: -e["score"])
    # interleave lanes so the pool head is never one topic repeated
    interleaved, pool = [], list(admitted)
    while pool:
        for entry in list(pool):
            if interleaved and interleaved[-1]["lane"] == entry["lane"] \
                    and any(e["lane"] != entry["lane"] for e in pool):
                continue
            interleaved.append(entry)
            pool.remove(entry)
    return {"admitted": interleaved, "rejected": rejected,
            "publisher_eligible": False, "review_required": True,
            "note": "Ranked review packages only; signed authorisation "
                    "chain remains the sole publish path."}

def matrix_for_run(run_index: int, seed: str,
                   history: list[dict] | None = None) -> dict:
    """GitHub Actions matrix for one scheduled run of the daily plan.

    The full day (9 slots) is planned deterministically from `seed`
    (the IST date in the workflow); each run takes its 3-slot slice, so
    lanes never repeat across the day's runs and caps hold day-wide.
    """
    if not 0 <= run_index < len(SCHEDULE_IST):
        raise ValueError(f"run_index must be 0..{len(SCHEDULE_IST) - 1}")
    day = plan_rotation(DAILY_PLANNED_PACKAGES, history, seed=seed)
    sl = day[run_index * SLOTS_PER_RUN:(run_index + 1) * SLOTS_PER_RUN]
    include = [{"lane": e["lane"], "seed_suffix": _SEED_SUFFIX[e["lane"]],
                "slot": e["slot"]} for e in sl if e["lane"]]
    if not include:
        raise ValueError("planned rotation produced no lanes for this run")
    return {"include": include}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--slots", type=int, default=9)
    p.add_argument("--seed", default="nine-lane")
    m = sub.add_parser("matrix")
    m.add_argument("--run-index", type=int, required=True)
    m.add_argument("--seed", required=True)
    sub.add_parser("lanes")
    args = parser.parse_args(argv)
    if args.cmd == "plan":
        print(json.dumps(plan_rotation(args.slots, seed=args.seed), indent=2))
    elif args.cmd == "matrix":
        print(json.dumps(matrix_for_run(args.run_index, args.seed)))
    else:
        print(json.dumps({lane: {"weight": p.weight, "daily_cap": p.daily_cap,
                                 "factual": p.factual,
                                 "quiz_template": p.quiz_template,
                                 "target_seconds": list(p.target_seconds),
                                 "rationale": p.rationale}
                          for lane, p in LANE_PROFILES.items()}, indent=2))
        print(json.dumps({"active_lanes": list(ACTIVE_LANES),
                          "retired_lanes": list(RETIRED_LANES),
                          "schedule_ist": list(SCHEDULE_IST),
                          "daily_planned_packages": DAILY_PLANNED_PACKAGES}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
