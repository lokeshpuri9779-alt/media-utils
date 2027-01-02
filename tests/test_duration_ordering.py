import unittest

from astra_v2.duration_ordering import (
    order_candidates_by_duration_band, predicted_seconds)


def story(cid, words, beats=4):
    per = words // beats
    counts = [per] * beats
    counts[-1] += words - per * beats
    return {"content_id": cid, "story_beats": [
        {"speech": " ".join(["word"] * count)} for count in counts]}


class PredictedSecondsTests(unittest.TestCase):
    def test_january_supply_predicts_under_band(self):
        # ~104 narration words shipped at ~34-38s on 2027-01-02.
        seconds = predicted_seconds(story("jan", 104))
        self.assertGreater(seconds, 33)
        self.assertLess(seconds, 45)

    def test_duration_ready_supply_predicts_in_band(self):
        seconds = predicted_seconds(story("ready", 154))
        self.assertGreaterEqual(seconds, 45)
        self.assertLessEqual(seconds, 60)

    def test_no_narration_is_unknown_not_zero(self):
        self.assertIsNone(predicted_seconds({"story_beats": []}))
        self.assertIsNone(predicted_seconds({"story_beats": [{"speech": " "}]}))
        self.assertIsNone(predicted_seconds(None))
        self.assertIsNone(predicted_seconds("story"))


class OrderingTests(unittest.TestCase):
    def test_in_band_first_shorter_kept_as_fallback(self):
        short, ready, near = story("short", 104), story("ready", 154), story("near", 120)
        ordered, summary = order_candidates_by_duration_band([short, ready, near])
        self.assertEqual([s["content_id"] for s in ordered],
                         ["ready", "near", "short"])
        self.assertEqual(summary["in_band"], 1)
        self.assertEqual(summary["total"], 3)
        self.assertFalse(summary["publisher_eligible"])

    def test_over_ceiling_goes_last_and_nothing_is_dropped(self):
        over, ready, unknown = story("over", 220), story("ready", 160), {"content_id": "x"}
        ordered, summary = order_candidates_by_duration_band([over, unknown, ready])
        self.assertEqual([s["content_id"] for s in ordered],
                         ["ready", "x", "over"])
        self.assertEqual(summary["over"], 1)
        self.assertEqual(len(ordered), 3)

    def test_stable_inside_band_and_identity_preserved(self):
        a, b = story("a", 150), story("b", 155)
        ordered, _ = order_candidates_by_duration_band([a, b])
        self.assertIs(ordered[0], a)
        self.assertIs(ordered[1], b)
        self.assertNotIn("publisher_eligible", a)

    def test_empty_input(self):
        ordered, summary = order_candidates_by_duration_band([])
        self.assertEqual(ordered, [])
        self.assertEqual(summary["total"], 0)


if __name__ == "__main__":
    unittest.main()
