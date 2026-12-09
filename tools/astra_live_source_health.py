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

    # Use live trend topics when available. Stable fallback topics still let
    # the probe test RSS access when Google Trends itself is unavailable.
    titles = [str(row.get("title") or "").strip() for row in trends if row.get("title")]
    fallback = ["India economy", "Mars mission"]
    for title in fallback:
        if len(titles) >= 2:
            break
        if title not in titles:
            titles.append(title)
    candidates = [{"title": title, "news": []} for title in titles[:2]]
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
