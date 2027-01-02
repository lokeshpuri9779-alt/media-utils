import unittest

from astra_v2.creative import packaged_short_title, reviewed_hook


class ReviewedHookTests(unittest.TestCase):
    def test_explicit_hook_wins(self):
        story = {"title": "The Otter and the Arrow Lake",
                 "hook": "The lake pointed backwards",
                 "central_conflict": "An otter must cross the lake"}
        self.assertEqual(reviewed_hook(story), "The lake pointed backwards")

    def test_central_conflict_first_clause_is_fallback(self):
        story = {"title": "The Fox and the Dawn Stop",
                 "central_conflict": "The dawn bus never arrives; "
                                     "the fox must walk home before dark"}
        self.assertEqual(reviewed_hook(story), "The dawn bus never arrives")

    def test_first_beat_headline_is_hook(self):
        # Live receipts carry an authored headline per beat; the first
        # beat is the opening hook the viewer sees.
        story = {"title": "The Fox, the Rabbit, and the Bell That Wouldn't Ring",
                 "story_beats": [{"headline": "The Bell Falls Silent"}]}
        self.assertEqual(reviewed_hook(story), "The Bell Falls Silent")

    def test_no_authored_hook_returns_empty(self):
        self.assertEqual(reviewed_hook({"title": "The Fox"}), "")
        self.assertEqual(reviewed_hook(None), "")
        self.assertEqual(reviewed_hook({"title": "X", "hook": "short"}), "")

    def test_overlong_hook_is_dropped_not_truncated(self):
        story = {"title": "The Fox",
                 "hook": "This authored hook is far too long to lead a title"}
        self.assertEqual(reviewed_hook(story), "")

    def test_hook_equal_to_title_is_dropped(self):
        story = {"title": "The Otter and the Arrow Lake",
                 "hook": "The Otter and the Arrow Lake"}
        self.assertEqual(reviewed_hook(story), "")


class PackagedShortTitleTests(unittest.TestCase):
    def test_hook_leads_short_title_with_tag_intact(self):
        title = packaged_short_title(
            "The Otter and the Arrow Lake", "The lake pointed backwards")
        self.assertEqual(
            title,
            "The lake pointed backwards: The Otter and the Arrow Lake #Shorts")
        self.assertLessEqual(len(title), 100)

    def test_no_hook_leaves_title_unchanged(self):
        self.assertEqual(
            packaged_short_title("The Fox and the Dawn Stop", ""),
            "The Fox and the Dawn Stop")


if __name__ == "__main__":
    unittest.main()
