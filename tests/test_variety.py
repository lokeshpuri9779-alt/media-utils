import hashlib
import unittest

from PIL import Image, ImageDraw

from astra_v2.variety import (
    CAMERA_MOVES, STYLE_PACKS, apply_style_frame, camera_frame,
    plan_batch, plan_variety, score_batch,
)


def synthetic_frame():
    img = Image.new("RGB", (270, 480), (90, 140, 180))
    d = ImageDraw.Draw(img)
    d.ellipse([90, 150, 180, 260], fill=(230, 180, 90))
    d.rectangle([0, 380, 270, 480], fill=(60, 90, 60))
    d.rectangle([30, 60, 110, 150], fill=(200, 80, 80))
    return img


def digest(img):
    return hashlib.sha256(img.tobytes()).hexdigest()


class TestVarietyPlan(unittest.TestCase):
    def test_deterministic_per_content_id(self):
        a = plan_variety("rayvan-ep1", [])
        b = plan_variety("rayvan-ep1", [])
        self.assertEqual(a["style"], b["style"])
        self.assertEqual(a["camera_moves"], b["camera_moves"])
        self.assertFalse(a["publisher_eligible"])

    def test_anti_repeat_style_window(self):
        first = plan_variety("vid-1", [])
        hist = [{"style": first["style"]}]
        for i in range(20):
            nxt = plan_variety(f"vid-x{i}", hist)
            self.assertNotEqual(nxt["style"], first["style"])

    def test_batch_rotates_styles_and_formats(self):
        plans = plan_batch([f"vid-{i}" for i in range(12)])
        styles = [p["style"] for p in plans]
        self.assertTrue(all(a != b for a, b in zip(styles, styles[1:])))
        self.assertGreaterEqual(len(set(styles)), 5)
        self.assertGreaterEqual(len({p["format"] for p in plans}), 4)
        self.assertEqual(score_batch(plans)["verdict"], "pass")

    def test_animation_plan_shape(self):
        plan = plan_variety("vid-anim", [], beats=7)
        self.assertEqual(len(plan["camera_moves"]), 7)
        self.assertTrue(set(plan["camera_moves"]) <= set(CAMERA_MOVES))
        self.assertEqual(plan["camera_moves"][-2], "shake_reveal")
        # no immediate camera/acting/expression repeats in middle beats
        for key in ("camera_moves", "acting_beats", "expressions"):
            v = plan[key]
            self.assertTrue(all(a != b for a, b in zip(v, v[1:])), key)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            plan_variety("", [])
        with self.assertRaises(ValueError):
            plan_variety("x", [], beats=2)


class TestStyleAndCameraAdapters(unittest.TestCase):
    def test_every_style_changes_frame_differently(self):
        frame = synthetic_frame()
        digests = {digest(apply_style_frame(frame, p.name))
                   for p in STYLE_PACKS}
        self.assertEqual(len(digests), len(STYLE_PACKS))
        self.assertNotIn(digest(frame), digests)

    def test_unknown_style_rejected(self):
        with self.assertRaises(ValueError):
            apply_style_frame(synthetic_frame(), "same_as_always")

    def test_camera_moves_produce_motion(self):
        frame = synthetic_frame()
        for move in ("push_in", "pan_right", "parallax_drift",
                     "shake_reveal", "whip_cliffhanger", "orbit_arc"):
            start = digest(camera_frame(frame, move, 0.0, duration=7.0))
            mid = digest(camera_frame(frame, move, 3.5, duration=7.0))
            end = digest(camera_frame(frame, move, 7.0, duration=7.0))
            self.assertNotEqual(start, end, move)
            self.assertEqual(camera_frame(frame, move, 3.5).size, frame.size)

    def test_camera_invalid(self):
        with self.assertRaises(ValueError):
            camera_frame(synthetic_frame(), "zoom_forever", 0.0)


class TestScoreBatch(unittest.TestCase):
    def test_monotonous_batch_fails(self):
        plans = [{"style": "storybook_3d", "format": "mystery",
                  "hook_type": "statement_shock", "ending": "cliffhanger",
                  "camera_moves": ["push_in"] * 7} for _ in range(8)]
        result = score_batch(plans)
        self.assertEqual(result["verdict"], "fail")
        self.assertTrue(result["reasons"])
        self.assertFalse(result["publisher_eligible"])

    def test_empty_batch_fails(self):
        self.assertEqual(score_batch([])["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
