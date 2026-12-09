import contextvars
import threading
import time
import unittest

from astra_v2.parallel_frame_renderer import (
    MAX_FRAME_WORKERS, configured_frame_workers, ordered_parallel_map,
)

_MARKER = contextvars.ContextVar("astra_test_marker", default="missing")


class ParallelFrameRendererTests(unittest.TestCase):
    def test_preserves_frame_order(self):
        values = list(ordered_parallel_map(lambda n: (time.sleep((5-n)*0.001), n)[1],
                                           range(6), max_workers=2, max_pending=3))
        self.assertEqual(values, list(range(6)))

    def test_bounds_in_flight_work(self):
        lock = threading.Lock()
        active = 0
        peak = 0

        def work(value):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            return value

        result = list(ordered_parallel_map(work, range(12), max_workers=2, max_pending=3))
        self.assertEqual(result, list(range(12)))
        self.assertLessEqual(peak, 2)
        self.assertGreaterEqual(peak, 2)

    def test_propagates_contextvars_to_each_worker(self):
        token = _MARKER.set("render-audit-context")
        try:
            values = list(ordered_parallel_map(lambda _: _MARKER.get(), range(5),
                                               max_workers=2, max_pending=2))
        finally:
            _MARKER.reset(token)
        self.assertEqual(values, ["render-audit-context"] * 5)

    def test_propagates_worker_exceptions(self):
        def work(value):
            if value == 2:
                raise RuntimeError("frame failed")
            return value
        with self.assertRaisesRegex(RuntimeError, "frame failed"):
            list(ordered_parallel_map(work, range(5), max_workers=2, max_pending=2))

    def test_worker_count_is_bounded_to_two(self):
        self.assertEqual(configured_frame_workers("1"), 1)
        self.assertEqual(configured_frame_workers("2"), 2)
        self.assertEqual(configured_frame_workers("8"), MAX_FRAME_WORKERS)
        with self.assertRaises(ValueError):
            configured_frame_workers("invalid")
        with self.assertRaises(ValueError):
            configured_frame_workers("0")


if __name__ == "__main__":
    unittest.main()
