"""Bounded retries with backoff for clearly idempotent steps only.

Audit req. 10: retries are almost absent for idempotent steps (installs,
downloads) while upload non-retry is correct and must stay that way. This
helper is deliberately narrow: the caller must opt in per call site, only
exception types the caller names are retried, attempts are bounded, and
the default delay schedule is deterministic (no jitter) so behaviour is
reproducible in tests and CI logs. Never use this around uploads,
publishing, payments, or any step whose outcome can be indeterminate.
"""
from __future__ import annotations

import math
import time


def call_with_backoff(operation, *, attempts: int = 3,
                      base_delay_seconds: float = 0.5,
                      max_delay_seconds: float = 8.0,
                      retryable_exceptions=(OSError,),
                      is_retryable=None, sleep=time.sleep):
    """Run ``operation()``, retrying retryable failures with backoff.

    ``is_retryable(exc) -> bool`` can further restrict which failures of
    the named types are retried (e.g. HTTP 429/5xx but not 404). The last
    failure is re-raised unchanged after ``attempts`` tries.
    """
    if type(attempts) is not int or attempts < 1:
        raise ValueError("retry_attempts_invalid")
    for value in (base_delay_seconds, max_delay_seconds):
        if not math.isfinite(float(value)) or float(value) < 0:
            raise ValueError("retry_delay_invalid")
    if not retryable_exceptions:
        raise ValueError("retry_exceptions_missing")
    delay = float(base_delay_seconds)
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except retryable_exceptions as exc:
            if attempt == attempts or (is_retryable is not None
                                       and not is_retryable(exc)):
                raise
            sleep(min(delay, float(max_delay_seconds)))
            delay *= 2
