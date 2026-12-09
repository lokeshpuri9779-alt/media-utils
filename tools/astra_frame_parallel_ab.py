"""Serial-vs-parallel Studio benchmark using one frozen narration/shot plan.

Both encodes share the exact same authored plan, Kokoro audio samples, and
scene timing. This isolates frame-composition parallelism from tiny voice
synthesis duration jitter between independent preview processes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import resource
import time

import studio_renderer as studio


_REPLAY_FIELDS = ("audio", "start", "voice_start", "duration", "end")


def _freeze_voice_plan(original):
    saved = {}

    def replay(plan, genre, **kwargs):
        if not saved:
            duration = original(plan, genre, **kwargs)
            if not plan or any(any(key not in shot for key in _REPLAY_FIELDS)
                               for shot in plan):
                raise RuntimeError("voice_plan_did_not_prepare_complete_shots")
            saved["duration"] = duration
            saved["shots"] = [
                {key: shot[key] for key in _REPLAY_FIELDS}
                for shot in plan
            ]
            return duration
        if len(plan) != len(saved["shots"]):
            raise RuntimeError("serial_parallel_story_plan_length_changed")
        for shot, timing in zip(plan, saved["shots"]):
            shot.update(timing)
        return saved["duration"]

    return replay


def _max_rss_kb():
    # Linux GitHub-hosted runners report ru_maxrss in KiB.
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def run(output_dir):
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    story = {
        "genre": "space",
        "content_id": "venus-spin",
        "hook": "ONE SPIN",
        "question": "Venus rotates slowly.",
        "answer": "243 Earth days per rotation.",
    }
    original_voice_plan = studio.voice_plan
    prior_workers = os.environ.get("ASTRA_STUDIO_FRAME_WORKERS")
    studio.voice_plan = _freeze_voice_plan(original_voice_plan)
    results = {}
    try:
        for workers in (1, 2):
            folder = root / f"{workers}-workers"
            folder.mkdir(parents=True, exist_ok=True)
            os.environ["ASTRA_STUDIO_FRAME_WORKERS"] = str(workers)
            output = folder / "studio.mp4"
            started = time.perf_counter()
            report = studio.render_short(dict(story), output)
            wall_seconds = time.perf_counter() - started
            if report["render_performance"]["frame_worker_count"] != workers:
                raise RuntimeError("configured_worker_count_mismatch")
            (folder / "studio.json").write_text(
                json.dumps(report, indent=2, default=str) + "\n",
                encoding="utf-8",
            )
            (folder / "time.json").write_text(json.dumps({
                "wall_seconds": round(wall_seconds, 3),
                "max_rss_kb": _max_rss_kb(),
                "rss_measurement": "process_high_water_mark",
            }, indent=2) + "\n", encoding="utf-8")
            results[workers] = report["render_performance"]
            print("ASTRA_STUDIO_FRAME_BENCHMARK_RENDER=" + json.dumps({
                "workers": workers,
                "frames": report["frames"],
                "duration": report["duration"],
                "frame_source_sha256": results[workers]["frame_source_sha256"],
                "frame_render_wall_seconds": results[workers]["frame_render_wall_seconds"],
                "encode_and_composition_seconds": results[workers]["encode_and_composition_seconds"],
            }, sort_keys=True), flush=True)
    finally:
        studio.voice_plan = original_voice_plan
        if prior_workers is None:
            os.environ.pop("ASTRA_STUDIO_FRAME_WORKERS", None)
        else:
            os.environ["ASTRA_STUDIO_FRAME_WORKERS"] = prior_workers
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    run(args.output_dir)
