"""Story-supply health report: why the publishable pool is emptying.

Diagnosis context (2027-01-01): live diagnostics showed supply total 161,
eligible 0, not_ready 64, seen 94, remaining pool 1. ``not_ready`` in
``creative.make_candidate`` means neither ``production_ready`` nor
``validation_candidate``. Locally that bucket is dominated by intentionally
unreviewed inventory (procedural drafts, autonomous proposals, series-lane
episodes) that must never be auto-promoted: the finite authored catalog is
what actually feeds the publisher, and it is consumed permanently by
history exclusion. This module makes that visible per source so
replenishment happens before the pool hits zero.

Read-only: grants no approval, changes no gate, publishes nothing.
``publisher_eligible`` is always False.
"""
from __future__ import annotations

import argparse
import collections
import json

LOW_WATER = 14  # ~2 weeks at 1/day; warn well before exhaustion
CRITICAL = 4     # matches creative.py ASTRA_STORY_SUPPLY_WARNING threshold


def _classify(story, excluded_ids, excluded_titles):
    if not isinstance(story, dict):
        return "invalid"
    if (story.get("content_id") in excluded_ids
            or str(story.get("title", "")).casefold().strip() in excluded_titles):
        return "seen"
    if not (story.get("production_ready") or story.get("validation_candidate")):
        kind = str(story.get("kind") or "unknown")
        return f"not_ready:{kind}"
    from astra_v2.publication_quality import publication_rejection
    rejection = publication_rejection(story)
    return f"publication_rejected:{rejection}" if rejection else "eligible"


def supply_report(sources, excluded_ids=(), excluded_titles=()):
    """Per-source breakdown. ``sources`` maps name -> iterable of story dicts."""
    excluded_ids = set(excluded_ids or ())
    excluded_titles = {str(t).casefold().strip() for t in (excluded_titles or ())}
    per_source = {}
    totals = collections.Counter()
    for name, stories in sources.items():
        counts = collections.Counter(
            _classify(s, excluded_ids, excluded_titles) for s in stories)
        per_source[name] = dict(sorted(counts.items()))
        totals.update(counts)
    eligible = totals.get("eligible", 0)
    status = ("critical" if eligible <= CRITICAL
              else "low" if eligible <= LOW_WATER else "healthy")
    return {
        "publisher_eligible": False,
        "status": status,
        "eligible": eligible,
        "low_water": LOW_WATER,
        "critical": CRITICAL,
        "totals": dict(sorted(totals.items())),
        "per_source": per_source,
        "action": ("replenish_authored_batch_now" if status == "critical"
                   else "schedule_authored_batch" if status == "low"
                   else "none"),
        "note": ("not_ready inventory is unreviewed by design and must not "
                 "be auto-promoted; replenish with authored/reviewed plots."),
    }


def live_sources():
    """Assemble the same catalogs creative.make_candidate uses (no network)."""
    from astra_v2.omniroute_local import catalog as routed
    from astra_v2.editorial_creative_source import load_editorial_stories
    from premium_stories import catalog as premium
    from astra_v2.original_stories import catalog as original
    from astra_v2.original_stories import story as make_original
    from astra_v2.original_replenishment import catalog as replenishment
    from astra_v2.procedural_stories import catalog as procedural
    from astra_v2.anthology_stories import catalog as anthology
    from astra_v2.free_story_engine import catalog as free
    from astra_v2.story_forge import catalog as forge
    from astra_v2.production_story_gate import approved_authored_candidates
    return {
        "routed_series": routed(set(), excluded_titles=set()),
        "editorial": load_editorial_stories(),
        "forge_approved": approved_authored_candidates(
            forge(set(), set(), limit=2048)),
        "anthology": anthology(),
        "free": free(),
        "original": original(),
        "replenishment": replenishment(make_original),
        "premium": premium(),
        "procedural_unreviewed": procedural(set(), limit=128),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", help="publisher state JSON for exclusions")
    args = parser.parse_args(argv)
    excluded_ids, excluded_titles = set(), set()
    if args.history:
        with open(args.history, encoding="utf-8") as fh:
            state = json.load(fh)
        for group in ("published", "pending", "reserved"):
            for record in (state.get(group) or {}).values():
                if isinstance(record, dict):
                    if record.get("content_id"):
                        excluded_ids.add(str(record["content_id"]))
                    if record.get("title"):
                        excluded_titles.add(
                            str(record["title"]).casefold().strip())
    report = supply_report(live_sources(), excluded_ids, excluded_titles)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if report["status"] == "critical" else 0


if __name__ == "__main__":
    raise SystemExit(main())
