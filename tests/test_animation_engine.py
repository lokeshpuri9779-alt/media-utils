import os
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from astra_v2 import animation_engine as ae


class EasingTests(unittest.TestCase):
    def test_endpoints(self):
        for name, fn in ae.EASINGS.items():
            self.assertAlmostEqual(fn(0.0), 0.0, places=6, msg=name)
            self.assertAlmostEqual(fn(1.0), 1.0, places=6, msg=name)

    def test_monotonic_core_easings(self):
        for name in ("linear", "ease_in", "ease_out", "ease_in_out",
                     "smoothstep"):
            vals = [ae.ease(name, i / 50) for i in range(51)]
            self.assertTrue(all(b >= a - 1e-9 for a, b in zip(vals, vals[1:])), name)
        # bounce hops back up by design, but stays in [0, 1]
        vals = [ae.bounce(i / 100) for i in range(101)]
        self.assertTrue(all(0.0 <= v <= 1.0 for v in vals))

    def test_back_anticipation_and_overshoot(self):
        self.assertLess(min(ae.ease_in_back(i / 50) for i in range(51)), 0.0)
        self.assertGreater(max(ae.ease_out_back(i / 50) for i in range(51)), 1.0)

    def test_elastic_settles(self):
        self.assertAlmostEqual(ae.elastic_lite(1.0), 1.0)
        self.assertLess(abs(ae.elastic_lite(0.95) - 1.0), 0.05)

    def test_unknown_easing_raises(self):
        with self.assertRaises(ValueError):
            ae.ease("wobble", 0.5)


class SquashTests(unittest.TestCase):
    def test_volume_preserving(self):
        for amount in (-0.4, -0.1, 0.1, 0.3, 0.5):
            sx, sy = ae.squash_factors(amount)
            self.assertAlmostEqual(sx * sy, 1.0, places=9)

    def test_sprite_dimensions(self):
        sprite = Image.new("RGBA", (100, 100))
        squashed = ae.squash_stretch(sprite, -0.25)
        self.assertLess(squashed.size[1], 100)
        self.assertGreater(squashed.size[0], 100)
        self.assertIs(ae.squash_stretch(sprite, 0), sprite)


class ParallaxTests(unittest.TestCase):
    def test_near_layer_moves_more_than_far(self):
        size = (400, 600)
        far = ae.Layer(Image.new("RGBA", (600, 800)), depth=0.1, offset=(-100, -100))
        near = ae.Layer(Image.new("RGBA", (600, 800)), depth=0.9, offset=(-100, -100))
        cam = ae.Camera(x=0.05, y=0.02)
        self.assertGreater(abs(ae.layer_offset(near, cam, size)[0] + 100),
                           abs(ae.layer_offset(far, cam, size)[0] + 100))

    def test_edge_safe_clamp(self):
        layer = ae.Layer(Image.new("RGBA", (600, 800)), depth=1.0, offset=(0, 0))
        dx, dy = ae.layer_offset(layer, ae.Camera(x=-0.12, y=-0.12), (400, 600))
        self.assertLessEqual(dx, 0)
        self.assertGreaterEqual(dx, 400 - 600)
        self.assertLessEqual(dy, 0)
        self.assertGreaterEqual(dy, 600 - 800)

    def test_composite_size_and_order(self):
        far = ae.Layer(Image.new("RGBA", (500, 700), (10, 10, 10, 255)), depth=0.0)
        near = ae.Layer(Image.new("RGBA", (100, 100), (200, 0, 0, 255)),
                        depth=1.0, offset=(50, 50))
        out = ae.composite_parallax((400, 600), [near, far])  # unordered input
        self.assertEqual(out.size, (400, 600))
        self.assertEqual(out.getpixel((60, 60)), (200, 0, 0))   # near on top
        self.assertEqual(out.getpixel((300, 300)), (10, 10, 10))


class CameraTests(unittest.TestCase):
    def test_moves_distinct_and_bounded(self):
        seen = set()
        for move in ae.CAMERA_MOVES:
            for p in (0.0, 0.25, 0.5, 0.75, 1.0):
                cam = ae.camera_at(move, p, seed=3)
                self.assertLessEqual(abs(cam.x), 0.12)
                self.assertLessEqual(abs(cam.y), 0.12)
                self.assertTrue(1.0 <= cam.zoom <= ae.MAX_ZOOM)
                self.assertLessEqual(abs(cam.rotation), ae.MAX_ROTATION_DEG)
            mid = ae.camera_at(move, 0.6, seed=3)
            seen.add((round(mid.x, 3), round(mid.y, 3),
                      round(mid.zoom, 3), round(mid.rotation, 2)))
        self.assertGreaterEqual(len(seen), 8)  # moves actually differ

    def test_aliases_and_unknown(self):
        self.assertEqual(ae.camera_at("push", 0.5), ae.camera_at("push_in", 0.5))
        with self.assertRaises(ValueError):
            ae.camera_at("dolly_zoom_9000", 0.5)

    def test_apply_camera_identity_and_size(self):
        frame = Image.new("RGB", (200, 300), (40, 80, 120))
        self.assertIs(ae.apply_camera(frame, ae.Camera()), frame)
        moved = ae.apply_camera(frame, ae.camera_at("orbit_arc", 0.5))
        self.assertEqual(moved.size, frame.size)

    def test_keyframe_path(self):
        path = [ae.Keyframe(0.0, ae.Camera(zoom=1.0)),
                ae.Keyframe(1.0, ae.Camera(x=0.1, zoom=1.2))]
        self.assertEqual(ae.sample_camera_path(path, -1).zoom, 1.0)
        self.assertEqual(ae.sample_camera_path(path, 5).zoom, 1.2)
        mid = ae.sample_camera_path(path, 0.5)
        self.assertTrue(1.0 < mid.zoom < 1.2 and 0.0 < mid.x < 0.1)

    def test_time_warps_monotonic_endpoints(self):
        for mode in ae.TIME_WARPS:
            vals = [ae.time_warp(i / 50, mode) for i in range(51)]
            self.assertAlmostEqual(vals[0], 0.0)
            self.assertAlmostEqual(vals[-1], 1.0)
            self.assertTrue(all(b >= a - 1e-9 for a, b in zip(vals, vals[1:])), mode)
        # slowmo lingers early; escalation is ahead of linear early
        self.assertLess(ae.time_warp(0.3, "slowmo_reveal"), 0.3)
        self.assertGreater(ae.time_warp(0.3, "fast_escalation"), 0.3)


class ActingTests(unittest.TestCase):
    def test_all_beats_produce_bounded_poses(self):
        for beat in ae.ACTING_BEATS:
            for t in (0.0, 0.4, 1.0, 1.9):
                pose = ae.acting_pose(beat, t, duration=2.0)
                self.assertLessEqual(abs(pose.dx), 0.2, beat)
                self.assertLessEqual(abs(pose.dy), 0.2, beat)
                self.assertTrue(0.4 <= pose.scale_x <= 1.3, beat)
                self.assertTrue(0.0 <= pose.mouth_open <= 1.0, beat)

    def test_head_turn_foreshortens(self):
        mid = ae.acting_pose("head_turn", 1.0, duration=2.0)
        self.assertLess(mid.scale_x, 0.75)
        self.assertAlmostEqual(ae.acting_pose("head_turn", 0.0).scale_x, 1.0)

    def test_recoil_moves_back_and_opens_mouth(self):
        pose = ae.acting_pose("recoil", 0.5, duration=2.0)
        self.assertLess(pose.dx, 0)
        self.assertGreater(pose.mouth_open, 0.3)
        self.assertEqual(pose.expression, "alarmed")

    def test_expression_schedule(self):
        sched = [(0.0, "curious"), (1.0, "alarmed"), (2.0, "relieved")]
        self.assertEqual(ae.expression_at(0.5, sched), "curious")
        self.assertEqual(ae.expression_at(1.0, sched), "alarmed")
        self.assertEqual(ae.expression_at(9.0, sched), "relieved")

    def test_paste_sprite_keeps_canvas(self):
        canvas = Image.new("RGB", (200, 300), (20, 20, 40))
        sprite = Image.new("RGBA", (60, 80), (220, 180, 60, 255))
        out = ae.paste_sprite(canvas, sprite, (100, 150),
                              ae.acting_pose("gesture_point", 0.5))
        self.assertEqual(out.size, canvas.size)
        self.assertNotEqual(out.getpixel((100, 150)), (20, 20, 40))


class LipFlapTests(unittest.TestCase):
    def test_envelope_mapping(self):
        self.assertEqual(ae.envelope_to_mouth(0.0), 0.0)
        self.assertEqual(ae.envelope_to_mouth(0.03), 0.0)      # dead-zone
        self.assertGreater(ae.envelope_to_mouth(0.3), 0.4)
        self.assertLessEqual(ae.envelope_to_mouth(5.0), 1.0)   # clamped
        vals = [ae.envelope_to_mouth(a / 20) for a in range(21)]
        self.assertTrue(all(b >= a for a, b in zip(vals, vals[1:])))

    def test_sequence_and_callable_envelopes(self):
        env = [0.0, 0.8, 0.0, 0.8]
        self.assertEqual(ae.mouth_openness(env, 0.0, sample_rate=1.0), 0.0)
        self.assertGreater(ae.mouth_openness(env, 1.0, sample_rate=1.0), 0.8)
        self.assertGreater(ae.mouth_openness(lambda t: 0.5, 0.0), 0.5)
        self.assertEqual(ae.mouth_openness(None, 1.0), 0.0)

    def test_draw_mouth_open_vs_closed_differ(self):
        face = Image.new("RGB", (100, 100), (240, 200, 170))
        closed = ae.draw_mouth(face, (30, 60, 70, 85), 0.0)
        opened = ae.draw_mouth(face, (30, 60, 70, 85), 1.0)
        self.assertNotEqual(ae.frame_hash(closed), ae.frame_hash(opened))
        self.assertEqual(face.getpixel((50, 72)), (240, 200, 170))  # copy


class ParticleTests(unittest.TestCase):
    def test_deterministic_and_bounded(self):
        for kind in ae.PARTICLE_KINDS:
            system = ae.ParticleSystem(kind, (540, 960), count=10000, seed=11)
            self.assertLessEqual(system.count, ae.MAX_PARTICLES, kind)
            self.assertEqual(system.positions_at(1.234),
                             system.positions_at(1.234), kind)
            self.assertNotEqual(system.positions_at(0.1),
                                system.positions_at(0.9), kind)

    def test_seed_changes_layout(self):
        a = ae.ParticleSystem("leaves", (540, 960), seed=1)
        b = ae.ParticleSystem("leaves", (540, 960), seed=2)
        self.assertNotEqual(a.positions_at(0.5), b.positions_at(0.5))

    def test_draw_changes_frame_keeps_size(self):
        frame = Image.new("RGB", (270, 480), (15, 25, 45))
        for kind in ae.PARTICLE_KINDS:
            out = ae.ParticleSystem(kind, frame.size).draw(frame, 0.7)
            self.assertEqual(out.size, frame.size, kind)
            self.assertNotEqual(ae.frame_hash(out), ae.frame_hash(frame), kind)

    def test_diya_anchors(self):
        system = ae.ParticleSystem("diya_flicker", (540, 960),
                                   anchors=((100, 800), (440, 820)))
        self.assertEqual(system.count, 2)
        pos = system.positions_at(0.3)
        self.assertAlmostEqual(pos[0][1], 800)
        self.assertAlmostEqual(pos[1][1], 820)


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.a = Image.new("RGB", (120, 200), (200, 40, 40))
        self.b = Image.new("RGB", (120, 200), (40, 40, 220))

    def test_endpoints_exact(self):
        for kind in ae.TRANSITION_KINDS:
            self.assertIs(ae.blend_transition(self.a, self.b, 0.0, kind), self.a, kind)
            self.assertIs(ae.blend_transition(self.a, self.b, 1.0, kind), self.b, kind)

    def test_midpoints_blend(self):
        for kind in ("fade", "dissolve", "slide", "zoom"):
            mid = ae.blend_transition(self.a, self.b, 0.5, kind)
            self.assertEqual(mid.size, self.a.size, kind)
            self.assertNotIn(ae.frame_hash(mid),
                             (ae.frame_hash(self.a), ae.frame_hash(self.b)), kind)

    def test_dissolve_deterministic(self):
        one = ae.blend_transition(self.a, self.b, 0.5, "dissolve", seed=5)
        two = ae.blend_transition(self.a, self.b, 0.5, "dissolve", seed=5)
        self.assertEqual(ae.frame_hash(one), ae.frame_hash(two))


class FpsPlannerTests(unittest.TestCase):
    def test_default_is_30_with_blur_lite(self):
        plan = ae.plan_fps(55.0)  # typical Short, volume priority
        self.assertEqual(plan.fps, 30)
        self.assertTrue(plan.motion_blur_lite)
        self.assertEqual(plan.frames, 1650)

    def test_short_clip_can_afford_60(self):
        plan = ae.plan_fps(5.0, encode_budget_s=180.0)
        self.assertEqual(plan.fps, 60)
        self.assertFalse(plan.motion_blur_lite)

    def test_tight_budget_forces_30(self):
        self.assertEqual(ae.plan_fps(5.0, encode_budget_s=2.0).fps, 30)

    def test_cost_scales_with_fps_and_resolution(self):
        c30 = ae.estimate_cost(10, 30)
        c60 = ae.estimate_cost(10, 60)
        self.assertAlmostEqual(c60["total_s"], 2 * c30["total_s"], places=6)
        half = ae.estimate_cost(10, 30, 540, 960)
        self.assertAlmostEqual(half["total_s"], c30["total_s"] / 4, places=6)

    def test_frame_times_and_blur(self):
        times = ae.frame_times(1.0, 30)
        self.assertEqual(len(times), 30)
        self.assertAlmostEqual(times[1] - times[0], 1 / 30)
        black = Image.new("RGB", (10, 10), (0, 0, 0))
        white = Image.new("RGB", (10, 10), (255, 255, 255))
        mid = ae.motion_blur_lite([black, white], weights=(0.5, 0.5))
        self.assertTrue(120 <= mid.getpixel((5, 5))[0] <= 135)


class SeamTests(unittest.TestCase):
    def test_disabled_is_identity(self):
        frame = Image.new("RGB", (200, 300), (30, 60, 90))
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(ae.enabled())
            self.assertIs(ae.animate_frame(frame, 1.0), frame)

    def test_enabled_moves_frame(self):
        frame = Image.new("RGB", (200, 300), (30, 60, 90))
        from PIL import ImageDraw
        ImageDraw.Draw(frame).ellipse((70, 100, 130, 180), fill=(230, 190, 80))
        with patch.dict(os.environ, {"ASTRA_ANIMATION": "1"}):
            out = ae.animate_frame(frame, 1.6, duration=2.0, move="push_in",
                                   particles=[ae.ParticleSystem("leaves", frame.size)])
        self.assertEqual(out.size, frame.size)
        self.assertNotEqual(ae.frame_hash(out), ae.frame_hash(frame))




class ArticulatedRigTests(unittest.TestCase):
    def _frame(self, draw_fn):
        img = Image.new("RGB", (720, 720), (240, 230, 210))
        draw_fn(ImageDraw.Draw(img, "RGBA"))
        return img

    def test_segment_end_joint_math(self):
        x, y = ae.segment_end((0, 0), 10, 90)
        self.assertAlmostEqual(x, 0, places=6)
        self.assertAlmostEqual(y, 10, places=6)

    def test_crow_flap_oscillates_and_frames_differ(self):
        angles = [ae.crow_flap_angle(t / 30) for t in range(30)]
        self.assertGreater(max(angles) - min(angles), 80)
        up = self._frame(lambda d: ae.draw_crow(
            d, ae.CrowPose(360, 360, 320, wing_angle=-65, leg_tuck=1)))
        down = self._frame(lambda d: ae.draw_crow(
            d, ae.CrowPose(360, 360, 320, wing_angle=42, leg_tuck=1)))
        self.assertNotEqual(ae.frame_hash(up), ae.frame_hash(down))

    def test_crow_beak_and_expression_change_pixels(self):
        closed = self._frame(lambda d: ae.draw_crow(
            d, ae.CrowPose(360, 360, 320, beak_open=0.0)))
        open_ = self._frame(lambda d: ae.draw_crow(
            d, ae.CrowPose(360, 360, 320, beak_open=1.0,
                           expression="alarmed")))
        self.assertNotEqual(ae.frame_hash(closed), ae.frame_hash(open_))

    def test_dadi_arm_raise_and_walk_change_pixels(self):
        down = self._frame(lambda d: ae.draw_dadi(
            d, ae.DadiPose(360, 700, 640, arm_raise=0.0)))
        raised = self._frame(lambda d: ae.draw_dadi(
            d, ae.DadiPose(360, 700, 640, arm_raise=1.0,
                           head_angle=-18, expression="joyful")))
        walking = self._frame(lambda d: ae.draw_dadi(
            d, ae.DadiPose(360, 700, 640, walk_phase=1.4, walking=1.0)))
        hashes = {ae.frame_hash(f) for f in (down, raised, walking)}
        self.assertEqual(len(hashes), 3)

if __name__ == "__main__":
    unittest.main()
