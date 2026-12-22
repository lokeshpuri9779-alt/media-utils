"""Cancel only ASTRA caption-batch runs that exceed their full runtime budget."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import subprocess

WORKFLOW_FILE = "astra-parallel-caption-batch.yml"
DEFAULT_MAX_AGE_MINUTES = 150


def stale_run_ids(runs: list[dict], now: datetime, max_age_minutes: int = DEFAULT_MAX_AGE_MINUTES) -> list[int]:
    """Return old, actively running batch IDs; queued/completed runs are untouched."""
    cutoff = now - timedelta(minutes=max_age_minutes)
    stale = []
    for run in runs:
        if run.get("status") != "in_progress":
            continue
        # Use the actual execution start, not creation/queue time. A run may
        # wait in GitHub's queue for hours and still be newly started.
        started_at = run.get("run_started_at")
        run_id = run.get("id")
        if not started_at or not isinstance(run_id, int):
            continue
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if started < cutoff:
            stale.append(run_id)
    return stale


def main() -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    max_age = int(os.environ.get("ASTRA_STALE_RUN_MAX_AGE_MINUTES", str(DEFAULT_MAX_AGE_MINUTES)))
    if max_age < 120:
        raise SystemExit("Refusing an unsafe stale-run threshold below 120 minutes")

    listing = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=100"],
        check=True, capture_output=True, text=True, timeout=35,
    )
    runs = json.loads(listing.stdout).get("workflow_runs", [])
    stale = stale_run_ids(runs, datetime.now(timezone.utc), max_age)
    if not stale:
        print(f"ASTRA_STALE_RUN_REAPER=clean; threshold_minutes={max_age}")
        return

    for run_id in stale:
        subprocess.run(
            ["gh", "api", "--method", "POST", f"repos/{repo}/actions/runs/{run_id}/cancel"],
            check=True, capture_output=True, text=True, timeout=35,
        )
        print(f"ASTRA_STALE_RUN_CANCEL_REQUESTED={run_id}")


if __name__ == "__main__":
    main()
