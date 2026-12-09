import contextvars
import threading
import time
import unittest

from PIL import Image, ImageDraw
from unittest.mock import patch

from astra_v2 import asset_usage_audit
from studio_renderer import font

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

    def test_cached_pillow_fonts_are_isolated_between_worker_threads(self):
        font.cache_clear()
        main_font = font(38)
        self.assertIs(main_font, font(38))
        self.assertGreater(font.cache_info().hits, 0)
        barrier = threading.Barrier(2)

        def load_font(_):
            instance = font(38)
            barrier.wait(timeout=5)
            return id(instance)

        worker_ids = list(ordered_parallel_map(
            load_font, range(2), max_workers=2, max_pending=2))
        self.assertEqual(len(set(worker_ids)), 2)


    def test_thread_local_font_renders_identically_to_serial_reference(self):
        font.cache_clear()
        def render_glyph(_):
            image = Image.new("RGB", (420, 90), (12, 18, 28))
            ImageDraw.Draw(image).text(
                (8, 8), "RAYVAN Studio parallel render 243",
                font=font(38), fill=(245, 245, 255))
            return image.tobytes()

        serial = render_glyph(None)
        parallel = list(ordered_parallel_map(
            render_glyph, range(2), max_workers=2, max_pending=2))
        self.assertEqual(parallel, [serial, serial])

    def test_propagates_worker_exceptions(self):
        def work(value):
            if value == 2:
                raise RuntimeError("frame failed")
            return value
        with self.assertRaisesRegex(RuntimeError, "frame failed"):
            list(ordered_parallel_map(work, range(5), max_workers=2, max_pending=2))

    def test_context_local_asset_receipts_are_safe_across_frames(self):
        with patch.dict("os.environ", {
            "ASTRA_ASSET_PACK_ENABLED": "1",
            "ASTRA_ASSET_PACK_AUDIT": "1",
            "ASTRA_VISUAL_REVIEW_SHEET": "0",
        }):
            self.assertTrue(asset_usage_audit.begin(
                {"content_id": "parallel-audit-test", "title": "Parallel audit"}, 2))
            def record(index):
                shot = index % 2 + 1
                asset_usage_audit.observe(
                    shot, {"scene": "test", "source_field": "test",
                           "matched_term": "test"},
                    "selected", "identity-" + str(shot))
                return shot
            list(ordered_parallel_map(record, range(40), max_workers=2, max_pending=4))
            state = asset_usage_audit._ACTIVE.get()
            self.assertEqual(set(state["shots"]), {1, 2})
            self.assertEqual(
                {item["status"] for item in state["shots"].values()}, {"selected"})
            self.assertFalse(asset_usage_audit.observing(1))
            self.assertFalse(asset_usage_audit.observing(2))
            asset_usage_audit._ACTIVE.set(None)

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
