import copy
import io
import json
import unittest
from contextlib import redirect_stdout

from astra_v2.anthology_art_audit import audit_catalog, audit_story, main
from astra_v2.anthology_stories import catalog


class AnthologyArtAuditTests(unittest.TestCase):
    def test_catalog_audit_is_read_only_and_fails_closed(self):
        before = catalog()
        snapshot = copy.deepcopy(before)
        report = audit_catalog(before)
        self.assertEqual(before, snapshot)
        self.assertEqual(report["story_count"], len(before))
        self.assertEqual(report["blocked_story_count"], 0)
        self.assertEqual(report["complete_story_count"], report["story_count"])
        self.assertFalse(report["artwork_approved"])
        self.assertFalse(report["publication_approved"])
        self.assertTrue(all(not row["art_direction_complete"]
                            or row["gap_count"] == 0
                            for row in report["stories"]))

    def test_scene_gaps_are_reported_by_exact_scene_and_field(self):
        story = {
            "content_id": "fixture-story",
            "title": "Fixture",
            "story_environment": "woodland",
            "story_cast": ["fox"],
            "visual_bible": {"characters": {"fox": "existing approved design"}},
            "story_beats": [
                {"speech": "The fox finds a key.",
                 "visual_prompt": "Fox finds key beside roots.",
                 "scene_environment": "garden gate"},
                {"speech": "The fox opens the gate.",
                 "visual_prompt": "Fox opens wooden gate."},
            ],
        }
        report = audit_story(story)
        self.assertEqual(report["gap_count"], 1)
        self.assertEqual(report["gaps"][0], {
            "scope": "scene", "scene_id": "002", "field": "scene_environment",
            "reason": "missing_scene_specific_authored_direction"})
        self.assertFalse(report["art_direction_complete"])
        self.assertFalse(report["artwork_approved"])
        self.assertFalse(report["publication_approved"])

    def test_complete_authored_direction_is_not_artwork_approval(self):
        story = {
            "content_id": "complete-direction-only",
            "title": "Direction only",
            "story_environment": "garden",
            "story_cast": ["fox"],
            "visual_bible": {"characters": {"fox": "red-brown fur"},
                             "style": "paper-cut illustration"},
            "story_beats": [{
                "speech": "Fox opens the gate.",
                "visual_prompt": "The fox pushes the wooden gate open.",
                "scene_environment": "sunlit garden gate",
            }],
        }
        report = audit_story(story)
        self.assertTrue(report["art_direction_complete"])
        self.assertEqual(report["gap_count"], 0)
        self.assertFalse(report["artwork_approved"])
        self.assertFalse(report["publication_approved"])

    def test_cli_prints_json_without_mutating_catalog(self):
        before = copy.deepcopy(catalog())
        output = io.StringIO()
        with redirect_stdout(output):
            main()
        report = json.loads(output.getvalue())
        self.assertEqual(report["story_count"], len(before))
        self.assertEqual(catalog(), before)
        self.assertFalse(report["artwork_approved"])
        self.assertFalse(report["publication_approved"])


    def test_authored_direction_batch_is_complete_but_not_approved(self):
        from astra_v2.anthology_stories import catalog

        selected = {
            "The Fox and the Stuck Garden Gate",
            "The Robot Who Collected Laughter",
            "The Last Firefly",
            "The Dog Who Guarded the Stars",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])


    def test_second_authored_direction_batch_is_complete_but_not_approved(self):
        selected = {
            "The Library of Unwritten Books",
            "The Ocean Above the City",
            "The Museum of Tomorrows",
            "The Garden on the Moon",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])


    def test_third_authored_direction_batch_is_complete_but_not_approved(self):
        selected = {
            "The Shadow That Was Late",
            "The Train to Nowhere",
            "The Baker Who Borrowed Sunrise",
            "The Cat in the Clocktower",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])


    def test_fourth_authored_direction_batch_is_complete_but_not_approved(self):
        selected = {
            "The Fox Who Borrowed Sunrise",
            "The Little Robot and the Kite",
            "The Bear Who Fixed the Moon",
            "The Penguin Who Delivered Snow",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])



    def test_fifth_authored_direction_batch_is_complete_but_not_approved(self):
        selected = {
            "The Monkey and the Missing Banana",
            "The Turtle and the Speedy Clock",
            "The Cloud That Wanted a Hat",
            "The Raccoon and the Midnight Bakery",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])


    def test_sixth_authored_direction_batch_is_complete_but_not_approved(self):
        selected = {
            "The Otter's Floating Library",
            "The Mouse and the Giant Bell",
            "The Owl's Backwards Map",
            "The Rabbit's Lost Shadow",
        }
        stories = [story for story in catalog() if story["title"] in selected]
        self.assertEqual({story["title"] for story in stories}, selected)
        for story in stories:
            report = audit_story(story)
            self.assertTrue(report["art_direction_complete"], report["gaps"])
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
            self.assertTrue(all(beat.get("scene_environment") for beat in story["story_beats"]))
            self.assertFalse(report["artwork_approved"])
            self.assertFalse(report["publication_approved"])


if __name__ == "__main__":
    unittest.main()
