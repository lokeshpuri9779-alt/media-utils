"""Read-only live probe of ASTRA's free public long-form news sources.

This diagnostic fetches Google Trends/News and Bing News RSS plus bounded public
publisher pages. It never generates content, renders media, uses API keys, or
publishes. The report deliberately omits article URLs and full source text.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.trend_source_collector import (
    TRENDS_URL,
    _parse_feed,
    _source_error_label,
    enrich_trends,
)


def summarize_topics(enriched: list[dict]) -> list[dict]:
    """Return only bounded source counts; never copy URLs or article text."""
    result = []
    for item in enriched:
        rows = item.get("news") if isinstance(item, dict) else []
        rows = rows if isinstance(rows, list) else []
        publishers = set()
        summary_count = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            summary = str(row.get("summary") or "").strip()
            publisher = str(row.get("publisher_domain") or row.get("source") or "").strip().lower()
            if len(summary) >= 55 and publisher:
                summary_count += 1
                publishers.add(publisher)
        result.append({
            "topic": str(item.get("title") or "")[:120],
            "source_items": len(rows),
            "usable_summaries": summary_count,
            "distinct_summary_publishers": len(publishers),
            "two_publisher_gate_met": len(publishers) >= 2,
        })
    return result


def select_probe_topics(trends: list[dict]) -> list[str]:
    """Pair one live trend with the previously failing production topic."""
    titles = [str(row.get("title") or "").strip()
              for row in trends if isinstance(row, dict) and row.get("title")]
    primary = titles[0] if titles else "India economy"
    if primary.casefold() == "mars mission":
        secondary = next(
            (title for title in titles[1:] if title.casefold() != primary.casefold()),
            "India economy",
        )
    else:
        secondary = "Mars mission"
    return [primary, secondary]


def run(output: str = "runtime-health/longform-source-health.json") -> dict:
    report = {
        "schema": "astra.longform.source-health.v1",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_public_rss",
        "paid_api_calls": 0,
        "rendered": False,
        "published": False,
        "trend_feed_items": 0,
        "trend_feed_error": None,
        "topics": [],
    }
    try:
        trends = _parse_feed(TRENDS_URL, 4)
        report["trend_feed_items"] = len(trends)
    except Exception as exc:
        trends = []
        report["trend_feed_error"] = _source_error_label(exc)

    # Always include Mars mission: production previously failed its source
    # gate for this exact topic. Pair it with one current trend when possible.
    candidates = [{"title": title, "news": []}
                  for title in select_probe_topics(trends)]
    try:
        enriched = enrich_trends(candidates, max_topics=2)
        report["topics"] = summarize_topics(enriched)
    except Exception as exc:
        report["enrichment_error"] = _source_error_label(exc)

    report["two_publisher_gate_met"] = any(
        item.get("two_publisher_gate_met") for item in report["topics"]
    )
    report["status"] = "source_ready" if report["two_publisher_gate_met"] else "evidence_blocked"
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("ASTRA_LIVE_LONGFORM_SOURCE_HEALTH=" + json.dumps(report, sort_keys=True), flush=True)
    return report


if __name__ == "__main__":
    run()
