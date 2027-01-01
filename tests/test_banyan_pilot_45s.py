import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "benchmarks"))
import banyan_pilot_45s as pilot


class BanyanPilot45Tests(unittest.TestCase):
    def test_scenes_cover_45s_contiguously(self):
        self.assertEqual(pilot.SCENES[0][0], 0)
        self.assertEqual(pilot.SCENES[-1][1], 45)
        for (_, b, _), (a2, _, _) in zip(pilot.SCENES, pilot.SCENES[1:]):
            self.assertEqual(b, a2)
        self.assertEqual([s[2] for s in pilot.SCENES],
                         ["village_intro", "kalu_wish", "coin_rain",
                          "leaf_morph", "dadi_proverb", "echo_cliffhanger"])

    def test_captions_cover_timeline_and_hook_first(self):
        self.assertEqual(pilot.CAPTIONS[0][0], 0.0)
        self.assertIn("backwards", pilot.CAPTIONS[0][2])
        self.assertEqual(pilot.CAPTIONS[-1][1], 45.0)
        for (a, b, _), (a2, _, _) in zip(pilot.CAPTIONS, pilot.CAPTIONS[1:]):
            self.assertLess(a, b)
            self.assertEqual(b, a2)

    def test_frames_render_at_scene_boundaries(self):
        for t in (0.5, 9.0, 17.0, 23.0, 34.0, 43.0):
            frame = pilot.frame_at(t)
            self.assertEqual(frame.size, (1080, 1920))

    def test_placeholder_audio_shape_and_level(self):
        audio = pilot.synth_audio()
        self.assertEqual(audio.shape, (45 * pilot.SR, 2))
        self.assertLessEqual(abs(int(audio.max())), 32767)
        self.assertGreater(int(abs(audio).mean()), 100)


if __name__ == "__main__":
    unittest.main()
