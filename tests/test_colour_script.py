import unittest

from astra_v2.colour_script import EMOTION_SCENE, IDENTITY, SCENES, scene, script_at


class ColourScriptTests(unittest.TestCase):
    def test_scenes_complete(self):
        keys = set(next(iter(SCENES.values())))
        for name, s in SCENES.items():
            self.assertEqual(set(s), keys, name)
            for c in s.values():
                self.assertTrue(all(0 <= v <= 255 for v in c), (name, c))

    def test_identity_fixed(self):
        for name in SCENES:
            merged = scene(name)
            for k, v in IDENTITY.items():
                self.assertEqual(merged[k], v)

    def test_script_interpolates_arc(self):
        start, mid, end = script_at(0), script_at(6.5), script_at(10.5)
        self.assertNotEqual(start["sky_top"], mid["sky_top"])
        self.assertNotEqual(mid["sky_top"], end["sky_top"])
        self.assertEqual(script_at(-5)["sky_top"], start["sky_top"])

    def test_emotion_scenes_exist(self):
        for s in EMOTION_SCENE.values():
            self.assertIn(s, SCENES)


if __name__ == "__main__":
    unittest.main()
