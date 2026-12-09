"""Bounded, deterministic frame-level parallelism for Studio.

The renderer remains a single ordered consumer (FFmpeg). Worker threads only
compose independent frames; output order is preserved and context-local audit
state is copied into each worker. The submission window bounds memory use.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import os


MAX_FRAME_WORKERS = 2


def configured_frame_workers(value: str | None = None) -> int:
    """Return a conservative worker count for the standard two-vCPU runner."""
    raw = os.getenv("ASTRA_STUDIO_FRAME_WORKERS", "2") if value is None else value
    try:
        requested = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("ASTRA_STUDIO_FRAME_WORKERS must be an integer") from exc
    if requested < 1:
        raise ValueError("ASTRA_STUDIO_FRAME_WORKERS must be at least one")
    return min(MAX_FRAME_WORKERS, requested)


def ordered_parallel_map(function, items, *, max_workers=2, max_pending=None):
    """Yield function(item) in input order with bounded parallel execution.

    Each task receives a distinct copied Context, preserving ContextVar-based
    compositor receipts without sharing an entered Context across threads.
    """
    if not callable(function):
        raise TypeError("function must be callable")
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise ValueError("max_workers must be a positive integer")
    if isinstance(max_pending, bool):
        raise ValueError("max_pending must be a positive integer")
    window = max_workers * 2 if max_pending is None else max_pending
    if not isinstance(window, int) or window < 1:
        raise ValueError("max_pending must be a positive integer")
    window = max(1, window)

    iterator = iter(items)
    if max_workers == 1:
        for item in iterator:
            yield function(item)
        return

    pending = deque()
    with ThreadPoolExecutor(max_workers=max_workers,
                            thread_name_prefix="astra-studio-frame") as pool:
        def submit_one():
            try:
                item = next(iterator)
            except StopIteration:
                return False
            context = copy_context()
            pending.append(pool.submit(context.run, function, item))
            return True

        for _ in range(window):
            if not submit_one():
                break
        while pending:
            future = pending.popleft()
            result = future.result()
            yield result
            submit_one()
