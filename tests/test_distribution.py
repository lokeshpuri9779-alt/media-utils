import unittest

from distribution import branded_description, distribution_state, packaging_plan, related_video, source_quality, optimize_title


class DistributionTests(unittest.TestCase):
    def test_tiny_source_is_not_ranked(self):
        self.assertIsNone(source_quality({"views": 3, "estimatedMinutesWatched": 30}))

    def test_retention_quality_beats_raw_clicks(self):
        data = {"videos": {"v1": {
            "genre": "science",
            "analytics_reports": {"traffic_sources": {"status": "available", "rows": [
                {"insightTrafficSourceType": "YT_SEARCH", "views": 100, "estimatedMinutesWatched": 40},
                {"insightTrafficSourceType": "RELATED_VIDEO", "views": 25, "estimatedMinutesWatched": 30},
            ]}}
        }}}
        state = distribution_state(data)
        self.assertEqual(state["mode"], "learn")
        self.assertEqual(state["ranked_sources"][0]["source"], "RELATED_VIDEO")

    def test_branding_and_short_to_long_route(self):
        data = {"videos": {"long1": {
            "genre": "space", "format": "long", "visibility": "public",
            "published_at": "2026-10-01T00:00:00+05:30"
        }}}
        text, plan = branded_description("A Venus story.", data, genre="space", fmt="short")
        self.assertIn("RAYVAN", text)
        self.assertIn("long1", text)
        self.assertEqual(plan["related_video_id"], "long1")

    def test_packaging_defaults_without_evidence(self):
        plan = packaging_plan({"videos": {}}, "tech", "short")
        self.assertEqual(plan["mode"], "explore")
        self.assertIn("strong_hook", plan["packaging_hints"])

    def test_excluded_video_never_trains_distribution(self):
        data = {"videos": {"owner": {
            "learning_excluded": True,
            "analytics_reports": {"traffic_sources": {"status": "available", "rows": [
                {"insightTrafficSourceType": "YT_SEARCH", "views": 1000, "estimatedMinutesWatched": 1000}
            ]}}
        }}}
        state = distribution_state(data)
        self.assertEqual(state["mode"], "explore")
        self.assertEqual(state["ranked_sources"], [])


    def test_title_packaging_is_bounded(self):
        plan={"packaging_hints":["curiosity_title"],"format":"short"}
        title=optimize_title("Venus rotates slowly #Shorts",plan,{"hook":"A VERY SLOW SPIN","format":"short"})
        self.assertIn("A VERY SLOW SPIN",title)
        self.assertIn("#Shorts",title)
        self.assertLessEqual(len(title),100)

    def test_explore_strong_hook_leads_short_title(self):
        # Analytics-blind explore mode must not silently drop a reviewed hook.
        plan = packaging_plan({"videos": {}}, "fiction", "short")
        title = optimize_title(
            "The Owl and the Bending Beam", plan,
            {"hook": "THE BEAM BENT BACK", "format": "short"},
        )
        self.assertEqual(title, "THE BEAM BENT BACK: The Owl and the Bending Beam #Shorts")

    def test_strong_hook_does_not_mutate_long_title(self):
        plan = {"packaging_hints": ["clear_title", "strong_hook"], "format": "long"}
        title = optimize_title(
            "Tobacco: What We Know So Far", plan,
            {"hook": "A VERY SLOW SPIN", "format": "long"},
        )
        self.assertEqual(title, "Tobacco: What We Know So Far")

    def test_search_clear_title_is_never_mutated(self):
        plan = {"packaging_hints": ["search_clear_title", "strong_hook"], "format": "short"}
        title = optimize_title(
            "Venus rotates slowly", plan,
            {"hook": "A VERY SLOW SPIN", "format": "short"},
        )
        self.assertEqual(title, "Venus rotates slowly #Shorts")

    def test_hook_not_duplicated_or_overlong(self):
        plan = {"packaging_hints": ["strong_hook"], "format": "short"}
        dup = optimize_title(
            "The beam bent back tonight", plan,
            {"hook": "THE BEAM BENT BACK", "format": "short"},
        )
        self.assertEqual(dup, "The beam bent back tonight #Shorts")
        long_hook = optimize_title(
            "The Owl and the Bending Beam", plan,
            {"hook": " ".join(["word"] * 20), "format": "short"},
        )
        self.assertEqual(long_hook, "The Owl and the Bending Beam #Shorts")

    def test_overlong_short_title_keeps_tag_intact(self):
        plan = {"packaging_hints": ["strong_hook"], "format": "short"}
        title = optimize_title(
            " ".join(["story"] * 40), plan, {"format": "short"},
        )
        self.assertLessEqual(len(title), 100)
        self.assertTrue(title.endswith(" #Shorts"))
        self.assertNotIn("  ", title)

    def test_no_hook_title_unchanged_but_tagged_once(self):
        plan = packaging_plan({"videos": {}}, "fiction", "short")
        title = optimize_title(
            "The Fox and the Dawn Stop #shorts", plan, {"format": "short"},
        )
        self.assertEqual(title, "The Fox and the Dawn Stop #Shorts")


if __name__ == "__main__":
    unittest.main()
