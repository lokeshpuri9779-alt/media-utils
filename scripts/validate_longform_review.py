#!/usr/bin/env python3
"""Validate a submitted long-form scene review against its immutable render packet."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from longform_visual_review import validate_review_packet


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", required=True, type=Path,
                        help="Directory containing the original render-report.json and rendered video")
    parser.add_argument("--review", required=True, type=Path,
                        help="Completed visual-review.json submitted by a human reviewer")
    args = parser.parse_args()

    try:
        review = json.loads(args.review.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"pass": False, "status": "invalid_review_json",
                          "failures": [str(exc)]}, sort_keys=True))
        return 2

    result = validate_review_packet(args.packet, review)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("pass") is True else 1


if __name__ == "__main__":
    sys.exit(main())
