"""Conservative explicit ownership continuity for story objects."""
import unittest
from astra_v2.prop_state_continuity import assign_prop_states


class PropOwnershipTests(unittest.TestCase):
    def test_transfer_drop_and_repickup(self):
        beats = [
            {"story_prop": "box", "story_prop_id": "a", "story_prop_owner": "fox"},
            {"story_prop": "box", "story_prop_id": "a", "speech": "The fox walked."},
            {"story_prop": "box", "story_prop_id": "a", "story_prop_owner": "rabbit"},
            {"story_prop": "box", "story_prop_id": "a", "story_prop_owner": None},
            {"story_prop": "box", "story_prop_id": "a", "story_prop_owner": "fox"},
        ]
        result = assign_prop_states(beats)
        self.assertEqual([x["story_prop_owner"] for x in result],
                         ["fox", "fox", "rabbit", None, "fox"])

    def test_same_type_instances_have_independent_owners(self):
        result = assign_prop_states([
            {"story_prop": "box", "story_prop_id": "a", "story_prop_owner": "fox"},
            {"story_prop": "box", "story_prop_id": "b", "story_prop_owner": "rabbit"},
            {"story_prop": "box", "story_prop_id": "a"},
            {"story_prop": "box", "story_prop_id": "b"},
        ])
        self.assertEqual(result[2]["story_prop_owner"], "fox")
        self.assertEqual(result[3]["story_prop_owner"], "rabbit")

    def test_no_invented_ownership(self):
        result = assign_prop_states([{"story_prop": "lantern", "speech": "The fox carried it."}])
        self.assertNotIn("story_prop_owner", result[0])

    def test_invalid_owner_rejected(self):
        for owner in ("", "  ", 123):
            with self.subTest(owner=owner), self.assertRaises(ValueError):
                assign_prop_states([{"story_prop": "box", "story_prop_owner": owner}])

    def test_input_is_not_modified(self):
        beat = {"story_prop": "box", "story_prop_owner": "fox"}
        assign_prop_states([beat])
        self.assertEqual(beat, {"story_prop": "box", "story_prop_owner": "fox"})


    def test_condition_timeline_is_scoped_to_prop_instance(self):
        result = assign_prop_states([
            {"story_prop": "key", "story_prop_id": "glass-key", "speech": "The key broke."},
            {"story_prop": "key", "story_prop_id": "spare-key", "speech": "The spare key is intact."},
            {"story_prop": "key", "story_prop_id": "glass-key", "speech": "She carried the key."},
            {"story_prop": "key", "story_prop_id": "spare-key", "speech": "She kept the spare."},
        ])
        self.assertEqual(result[0]["story_prop_state"], "damaged")
        self.assertNotIn("story_prop_state", result[1])
        self.assertEqual(result[2]["story_prop_state"], "damaged")
        self.assertNotIn("story_prop_state", result[3])

    def test_owner_and_condition_both_persist_across_consecutive_shots(self):
        result = assign_prop_states([
            {"story_prop": "glass key", "story_prop_id": "key-01",
             "story_prop_owner": "mara", "story_prop_state": "intact"},
            {"story_prop": "glass key", "story_prop_id": "key-01",
             "speech": "Mara broke the key."},
            {"story_prop": "glass key", "story_prop_id": "key-01",
             "story_prop_owner": "timeline_double"},
            {"story_prop": "glass key", "story_prop_id": "key-01"},
        ])
        self.assertEqual([shot["story_prop_owner"] for shot in result],
                         ["mara", "mara", "timeline_double", "timeline_double"])
        self.assertEqual([shot["story_prop_state"] for shot in result],
                         ["intact", "damaged", "damaged", "damaged"])

    def test_different_prop_instances_do_not_inherit_each_others_owner(self):
        result = assign_prop_states([
            {"story_prop": "radio", "story_prop_id": "radio-a",
             "story_prop_owner": "mara"},
            {"story_prop": "radio", "story_prop_id": "radio-b",
             "story_prop_owner": "timeline_double"},
            {"story_prop": "radio", "story_prop_id": "radio-a"},
            {"story_prop": "radio", "story_prop_id": "radio-b"},
        ])
        self.assertEqual(result[2]["story_prop_owner"], "mara")
        self.assertEqual(result[3]["story_prop_owner"], "timeline_double")


if __name__ == "__main__":
    unittest.main()
