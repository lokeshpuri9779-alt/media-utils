"""Read-only authenticated verification of the dedicated serial journal branch."""
from __future__ import annotations
import argparse
import json
from astra_v2.caption_lane_github_cas import GitHubCLIAdapter, BRANCH, JOURNAL_PATH
from astra_v2.caption_lane_serial_journal import validate_serial_journal
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest

def verify() -> dict:
    adapter = GitHubCLIAdapter()
    ref_before = adapter.read_ref(BRANCH)
    journal = adapter.read_journal(ref_before, JOURNAL_PATH)
    report = validate_serial_journal(journal)
    ref_after = adapter.read_ref(BRANCH)
    if ref_before != ref_after:
        raise RuntimeError("journal_branch_changed_during_read")
    return {
        "schema": "astra.caption.github_journal_readback.v1",
        "repository": adapter.repository,
        "branch": BRANCH,
        "path": JOURNAL_PATH,
        "ref_sha": ref_before,
        "journal_digest": canonical_journal_digest(journal),
        "journal": journal,
        "event_count": report["event_count"],
        "completed_lanes": report["completed_lanes"],
        "publication_authorized": False,
        "upload_called": False,
        "write_performed": False,
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    args = parser.parse_args()
    result = verify()
    rendered = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as stream:
            stream.write(rendered)
    print(rendered, end="")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
