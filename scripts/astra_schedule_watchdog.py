#!/usr/bin/env python3
"""Detect missed ASTRA caption production runs and dispatch one bounded recovery run."""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
OWNER_REPO = os.environ["GITHUB_REPOSITORY"]
WORKFLOW = os.environ.get("ASTRA_CAPTION_WORKFLOW", "astra-parallel-caption-batch.yml")
MAX_GAP_MINUTES = int(os.environ.get("ASTRA_WATCHDOG_MAX_GAP_MINUTES", "25"))
FAILURE_RETRY_MINUTES = int(os.environ.get("ASTRA_WATCHDOG_FAILURE_RETRY_MINUTES", "45"))
RECOVERY_COOLDOWN_MINUTES = int(os.environ.get("ASTRA_WATCHDOG_RECOVERY_COOLDOWN_MINUTES", "20"))
# Planned caption-batch slots (UTC) after the nine-lane cut to 3 starts/day.
# The watchdog must be plan-aware: a gap is only overdue when a planned slot
# was missed, not merely because MAX_GAP_MINUTES elapsed between slots.
PLANNED_SLOTS_UTC = tuple(
    part.strip() for part in os.environ.get(
        "ASTRA_WATCHDOG_PLANNED_SLOTS_UTC", "01:30,07:30,10:30"
    ).split(",") if part.strip()
)
SLOT_GRACE_MINUTES = int(os.environ.get("ASTRA_WATCHDOG_SLOT_GRACE_MINUTES", "90"))
NOW = dt.datetime.now(dt.timezone.utc)
ACTIVE_STATUSES = {"queued", "in_progress", "waiting", "requested", "pending"}
RECOVERABLE_EVENTS = {"schedule", "workflow_dispatch", "push"}
FAILED_CONCLUSIONS = {"failure", "timed_out", "cancelled"}


def _headers():
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "astra-schedule-watchdog",
    }


def get_json(url):
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)


def dispatch_workflow():
    """Start exactly one main-branch caption generation run after stale/failed-run checks."""
    url = f"{API}/repos/{OWNER_REPO}/actions/workflows/{urllib.parse.quote(WORKFLOW)}/dispatches"
    body = json.dumps({"ref": "main"}).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={**_headers(), "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as response:
        return response.status in (201, 204)


def latest_due_slot(now, slots=PLANNED_SLOTS_UTC, grace_minutes=SLOT_GRACE_MINUTES):
    """Most recent planned slot whose grace period has fully elapsed, or None."""
    due = None
    for day_offset in (0, -1):
        day = (now + dt.timedelta(days=day_offset)).date()
        for slot in slots:
            hour, minute = (int(part) for part in slot.split(":"))
            slot_time = dt.datetime.combine(day, dt.time(hour, minute), tzinfo=dt.timezone.utc)
            if slot_time + dt.timedelta(minutes=grace_minutes) <= now:
                if due is None or slot_time > due:
                    due = slot_time
    return due


def parse_time(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def main():
    if MAX_GAP_MINUTES < 10 or FAILURE_RETRY_MINUTES < 10 or RECOVERY_COOLDOWN_MINUTES < 10:
        raise ValueError("Watchdog thresholds must each be at least 10 minutes")

    params = urllib.parse.urlencode({"per_page": 100})
    url = f"{API}/repos/{OWNER_REPO}/actions/workflows/{urllib.parse.quote(WORKFLOW)}/runs?{params}"
    runs = get_json(url).get("workflow_runs", [])
    main_runs = [
        run for run in runs
        if run.get("head_branch") == "main"
        and run.get("event") in RECOVERABLE_EVENTS
        and run.get("created_at")
    ]
    scheduled = sorted(
        (run for run in main_runs if run.get("event") == "schedule"),
        key=lambda run: run["created_at"], reverse=True,
    )
    latest_schedule = scheduled[0] if scheduled else None
    # Push-triggered runs can keep an active caption job from being duplicated,
    # but unrelated commits must never reset the production-activity clock.
    activity_runs = [
        run for run in main_runs
        if run.get("event") in {"schedule", "workflow_dispatch"}
    ]
    latest_activity = max(activity_runs, key=lambda run: run["created_at"], default=None)
    age = (
        round((NOW - parse_time(latest_activity["created_at"])).total_seconds() / 60, 1)
        if latest_activity else None
    )
    active = [run for run in main_runs if run.get("status") in ACTIVE_STATUSES]
    recent_recoveries = [
        run for run in main_runs
        if run.get("event") == "workflow_dispatch"
        and (NOW - parse_time(run["created_at"])).total_seconds() / 60
        <= RECOVERY_COOLDOWN_MINUTES
    ]

    due_slot = latest_due_slot(NOW) if PLANNED_SLOTS_UTC else None
    if due_slot is not None:
        # Activity counts for a slot if it started shortly before it (early
        # dispatch) or any time after it.
        slot_covered = bool(
            latest_activity
            and parse_time(latest_activity["created_at"]) >= due_slot - dt.timedelta(minutes=15)
        )
        gap_due = not slot_covered
    else:
        gap_due = age is None or age > MAX_GAP_MINUTES
    failed_due = bool(
        latest_activity
        and latest_activity.get("conclusion") in FAILED_CONCLUSIONS
        and age is not None
        and age > FAILURE_RETRY_MINUTES
    )
    recovery_reason = (
        "recent_caption_failure" if failed_due
        else "caption_activity_gap" if gap_due
        else None
    )

    event = os.getenv("GITHUB_EVENT_NAME", "")
    ref = os.getenv("GITHUB_REF", "")
    upstream_branch = os.getenv("ASTRA_WATCHDOG_UPSTREAM_BRANCH", "")
    upstream_workflow = os.getenv("ASTRA_WATCHDOG_UPSTREAM_WORKFLOW", "")
    auto_enabled = os.getenv("ASTRA_WATCHDOG_AUTO_RECOVERY", "0") == "1"
    trusted_direct_trigger = event in {"schedule", "workflow_dispatch"} and ref == "refs/heads/main"
    trusted_scheduled_probe = (
        event == "workflow_run"
        and ref == "refs/heads/main"
        and upstream_branch == "main"
        and upstream_workflow in {
            "ASTRA Ten-Minute Development Checks",
            "ASTRA Caption Batch Stale-Run Reaper",
        }
    )
    trusted_trigger = trusted_direct_trigger or trusted_scheduled_probe
    recovery_dispatched = False
    skipped_reason = None

    if recovery_reason:
        if not auto_enabled:
            skipped_reason = "auto_recovery_disabled"
        elif not trusted_trigger:
            skipped_reason = "untrusted_trigger_or_ref"
        elif active:
            skipped_reason = "caption_run_already_active"
        elif recent_recoveries:
            skipped_reason = "recovery_cooldown_active"
        else:
            recovery_dispatched = bool(dispatch_workflow())
            if not recovery_dispatched:
                skipped_reason = "dispatch_not_confirmed"

    result = {
        "checked_at": NOW.isoformat(),
        "workflow": WORKFLOW,
        "scheduled_runs_sampled": len(scheduled),
        "latest_scheduled_run": latest_schedule.get("html_url") if latest_schedule else None,
        "latest_scheduled_created_at": latest_schedule.get("created_at") if latest_schedule else None,
        "latest_scheduled_conclusion": latest_schedule.get("conclusion") if latest_schedule else None,
        "latest_activity_run": latest_activity.get("html_url") if latest_activity else None,
        "latest_activity_event": latest_activity.get("event") if latest_activity else None,
        "latest_activity_conclusion": latest_activity.get("conclusion") if latest_activity else None,
        "minutes_since_latest_activity": age,
        "threshold_minutes": MAX_GAP_MINUTES,
        "planned_slots_utc": list(PLANNED_SLOTS_UTC),
        "slot_grace_minutes": SLOT_GRACE_MINUTES,
        "latest_due_slot_utc": due_slot.isoformat() if due_slot else None,
        "failure_retry_minutes": FAILURE_RETRY_MINUTES,
        "active_caption_runs": len(active),
        "recovery_cooldown_minutes": RECOVERY_COOLDOWN_MINUTES,
        "recovery_reason": recovery_reason,
        "recovery_dispatched": recovery_dispatched,
        "recovery_skipped_reason": skipped_reason,
        "auto_recovery_enabled": auto_enabled,
        "alert": recovery_reason is not None,
        "monitor_only": not recovery_dispatched,
    }
    print(json.dumps(result, indent=2))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("## ASTRA publisher schedule watchdog\n\n")
            out.write(f"- Status: {'RECOVERY DISPATCHED' if recovery_dispatched else 'ALERT' if result['alert'] else 'OK'}\n")
            out.write(f"- Latest scheduled run: {result['latest_scheduled_run']}\n")
            out.write(f"- Minutes since latest caption production activity: {age}\n")
            out.write(f"- Recovery reason: {recovery_reason or 'none'}\n")
            out.write(f"- Recovery dispatch: {recovery_dispatched}\n")
            if skipped_reason:
                out.write(f"- Recovery skipped: {skipped_reason}\n")
            out.write("- Dispatch target: one main-branch caption generation run; no story/video preload and no publication bypass.\n")
    if result["alert"]:
        print("::warning::ASTRA caption production activity is overdue or its latest run failed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, ValueError, KeyError) as exc:
        print(f"::warning::ASTRA watchdog could not assess or recover scheduling: {type(exc).__name__}")
        sys.exit(1)  # Surface a failed monitor run; this job never gates the publisher.
