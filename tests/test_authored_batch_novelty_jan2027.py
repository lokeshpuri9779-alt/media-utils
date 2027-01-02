"""Illusion-of-novelty supply batch authored 2027-01-02.

Lokesh's topic: things that look brand new but are old, renamed,
retold or only newly noticed. The batch must stay duration-ready
(45-60s band), scene-resolvable and wired into the forge catalogue as
authored supply -- while still granting no publication approval by
itself.
"""
import re
import unittest

from astra_v2.authored_batch_novelty_jan2027 import PLOTS
from astra_v2.duration_ordering import predicted_seconds
from astra_v2.openai_creative import VISUALS
from astra_v2.story_forge import AUTHORED_BATCH_NOVELTY_JAN2027, AUTHORED_KEYS
from astra_v2.visual_artifact_backdrop import SCENE_TERMS


def beat_scene(speech, visual):
    text = f"{visual}: {speech}".casefold()
    best = None
    for scene, terms in SCENE_TERMS.items():
        for term in terms:
            if re.search(r"\b" + re.escape(term) + r"\b", text):
                if best is None or len(term) > best[0]:
                    best = (len(term), scene)
    return best[1] if best else None


class AuthoredBatchNoveltyTests(unittest.TestCase):
    def test_batch_is_wired_as_authored_supply(self):
        self.assertEqual(len(PLOTS), 6)
        self.assertIs(AUTHORED_BATCH_NOVELTY_JAN2027, PLOTS)
        for key, _title, _genre, _beats in PLOTS:
            self.assertIn(key, AUTHORED_KEYS)

    def test_keys_titles_and_narrations_are_unique(self):
        self.assertEqual(len({row[0] for row in PLOTS}), len(PLOTS))
        self.assertEqual(len({row[1].casefold() for row in PLOTS}), len(PLOTS))
        narrations = {" ".join(beat[1] for beat in row[3]).casefold()
                      for row in PLOTS}
        self.assertEqual(len(narrations), len(PLOTS))

    def test_every_story_is_duration_ready(self):
        for key, _title, _genre, beats in PLOTS:
            with self.subTest(key=key):
                self.assertEqual(len(beats), 4)
                words = sum(len(beat[1].split()) for beat in beats)
                self.assertGreaterEqual(words, 130)
                self.assertLessEqual(words, 160)
                story = {"story_beats": [{"speech": beat[1]}
                                         for beat in beats]}
                seconds = predicted_seconds(story)
                self.assertIsNotNone(seconds)
                self.assertGreaterEqual(seconds, 45.0)
                self.assertLessEqual(seconds, 60.0)

    def test_protagonist_visual_matches_supported_species(self):
        for key, _title, _genre, beats in PLOTS:
            with self.subTest(key=key):
                species = key.split("-", 1)[0]
                self.assertIn(species, VISUALS)
                self.assertTrue(all(beat[2] == species for beat in beats))
                self.assertIn(species, beats[0][1].casefold())

    def test_each_story_resolves_to_one_scene(self):
        scenes = []
        for key, _title, _genre, beats in PLOTS:
            with self.subTest(key=key):
                resolved = {beat_scene(beat[1], beat[2]) for beat in beats}
                resolved.discard(None)
                self.assertEqual(len(resolved), 1, resolved)
                self.assertIsNotNone(beat_scene(beats[0][1], beats[0][2]))
                scenes.append(next(iter(resolved)))
        self.assertEqual(len(set(scenes)), len(PLOTS))

    def test_hooks_fit_title_packaging(self):
        for _key, title, _genre, beats in PLOTS:
            self.assertLessEqual(len(title), 60)
            self.assertLessEqual(len(beats[0][0]), 48)


if __name__ == "__main__":
    unittest.main()
