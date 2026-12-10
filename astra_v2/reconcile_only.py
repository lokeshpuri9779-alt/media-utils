"""Quota-light reconciliation of already-submitted YouTube uploads.

This module never creates media, selects stories, or uploads. It is intended
for failed-preload recovery so provider failures cannot strand pending IDs.
"""
from __future__ import annotations

import json
from pathlib import Path

from astra_v2.control import STATE_FILE, REPORT_FILE, read_json, utcnow, write_json
from astra_v2.preflight import reconcile_pending
from astra_v2.run import channel_config
from astra_v2.youtube import Youtube


def main():
    state = read_json(STATE_FILE)
    if state.get("version") != 2 or not isinstance(state.get("pending"), dict):
        raise RuntimeError("Missing or invalid V2 journal; refusing reconciliation.")

    report = {
        "at": utcnow().isoformat(),
        "outcome": "no_pending",
        "channel": "rayvan",
        "confirmed": [],
        "still_processing": [],
        "needs_review": [],
        "pending_count": len(state["pending"]),
        "mode": "reconcile_only",
    }

    # Avoid OAuth and YouTube API quota entirely when there is nothing to check.
    if not state["pending"]:
        print("ASTRA_RECONCILE_ONLY=" + json.dumps(report, ensure_ascii=False))
        return report

    channel_name, expected_id = channel_config()
    report["channel"] = channel_name
    try:
        with Youtube(expected_id) as youtube:
            youtube.authorize()  # channel-lock before any status lookup
            confirmed, pending, review = reconcile_pending(youtube, state, channel_name)
        report.update(
            confirmed=confirmed,
            still_processing=pending,
            needs_review=review,
            pending_count=len(state.get("pending", {})),
        )
        if confirmed:
            report["outcome"] = "confirmed"
            # A confirmed pending upload is the only event allowed to wake the
            # next production preload. Persist this intent so a transient
            # workflow-dispatch failure can be retried by the next poll.
            previous_wake = state.get("pending_preload_wake")
            previous_ids = (previous_wake.get("confirmed_ids", [])
                            if isinstance(previous_wake, dict) else [])
            if not isinstance(previous_ids, list):
                previous_ids = []
            state["pending_preload_wake"] = {
                "confirmed_ids": sorted(set(str(x) for x in previous_ids + confirmed)),
                "at": report["at"],
            }
        elif review:
            report["outcome"] = "needs_review"
        else:
            report["outcome"] = "processing"
        state["last_reconciliation_at"] = report["at"]
        state["last_reconciliation_outcome"] = report["outcome"]
        state.pop("last_reconciliation_error", None)
        write_json(STATE_FILE, state)
    except Exception as exc:
        state["last_reconciliation_at"] = report["at"]
        state["last_reconciliation_outcome"] = "failure"
        state["last_reconciliation_error"] = type(exc).__name__ + ": " + str(exc)[:250]
        write_json(STATE_FILE, state)
        report.update(outcome="failure", reason=state["last_reconciliation_error"])
        raise
    finally:
        Path("runtime-health").mkdir(parents=True, exist_ok=True)
        Path("runtime-health/astra-reconcile-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    print("ASTRA_RECONCILE_ONLY=" + json.dumps(report, ensure_ascii=False))
    return report


if __name__ == "__main__":
    main()
