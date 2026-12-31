"""Regression tests for ASTRA's authored and opt-in draft story inventory."""
import unittest
from unittest.mock import patch

from astra_v2.story_forge import PILLOW_DUO_PLOTS, PLOTS, REWRITTEN_PLOTS, NEW_AUTHORED_PLOTS, EDITORIAL_OCT2026_PLOTS, CROSSGENRE_DIRECTED_24, AUTHORED_REPLENISHMENT_OCT2026, AUTHORED_BATCH_341, AUTHORED_BATCH_364, AUTHORED_BATCH_407, AUTHORED_BATCH_420, AUTHORED_BATCH_421, AUTHORED_BATCH_422, AUTHORED_BATCH_423, AUTHORED_BATCH_424, AUTHORED_BATCH_473, AUTHORED_BATCH_526, AUTHORED_BATCH_DURATION_READY, AUTHORED_BATCH_RUNWAY_DEC2026, AUTHORED_BATCH_DEC11_2026, AUTHORED_BATCH_DEC19_2026, DRAFT_CAUSAL_ARCS, DRAFT_PROBLEMS, catalog, draft_catalog, editorial_screen, plot_fingerprint
from astra_v2.publication_quality import publication_rejection
from astra_v2.story_inventory import inventory as story_inventory


class StoryInventoryTests(unittest.TestCase):
    def test_latest_authored_batch_has_explicit_renderer_decisions(self):
        from astra_v2.production_story_gate import candidate_issues
        latest_titles = {row[1] for row in AUTHORED_BATCH_473}
        records = [story for story in catalog(limit=2000)
                   if story["title"] in latest_titles]
        self.assertEqual(len(records), len(latest_titles))
        missing_scene_art = {"The Heron and the Ferry Bell"}
        for story in records:
            with self.subTest(title=story["title"]):
                # Match the publisher's Studio-enabled production preflight,
                # regardless of CI runner environment defaults.
                with patch.dict("os.environ", {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
                    issues = candidate_issues(story)
                if story["title"] in missing_scene_art:
                    # Do not claim a generic signal graphic depicts the bell.
                    # A future approved, semantic artwork integration may clear
                    # the blocker; other failures still fail this regression.
                    self.assertTrue(not issues or (
                        len(issues) == 1 and
                        issues[0].startswith("publication_renderer_incompatible:") and
                        "signal_graphic_does_not_depict_narrated_event" in issues[0]
                    ), issues)
                elif story["title"] == "The Mole and the Turning Market Signs":
                    # The final beat explicitly requires a carpenter to
                    # secure the market pegs. A mole/background icon does not
                    # establish that the narrated human action was depicted.
                    # Require verified scene artwork before publication.
                    self.assertEqual(len(issues), 2, issues)
                    self.assertTrue(any(issue.startswith(
                        "publication_renderer_incompatible: shot 4:") for issue in issues), issues)
                    self.assertTrue(any(issue.startswith("scene_4_") for issue in issues), issues)
                    self.assertTrue(all(
                        "human_actor_not_supported_by_directed_icons" in issue
                        for issue in issues
                    ), issues)
                elif "hedgehog" in story["title"].casefold():
                    # Hedgehogs are not in the supported puppet actor library;
                    # require verified scene artwork rather than a substitute.
                    self.assertEqual(len(issues), 1, issues)
                    self.assertTrue(issues[0].startswith(
                        "publication_renderer_incompatible: shot 1:"), issues)
                    self.assertIn(
                        "unsupported animal actor requires verified scene artwork: hedgehog",
                        issues[0],
                    )
                elif story["title"] == "The Badger and the Midnight Sprinklers":
                    # Unsupported badger puppets must fail closed until a
                    # verified, scene-matched artwork path is available.
                    self.assertEqual(len(issues), 1, issues)
                    self.assertTrue(issues[0].startswith(
                        "publication_renderer_incompatible: shot 1:"), issues)
                    self.assertIn(
                        "unsupported animal actor requires verified scene artwork: badger",
                        issues[0],
                    )
                else:
                    self.assertEqual(issues, [])

    def test_batch_526_has_explicit_renderer_decisions(self):
        from astra_v2.production_story_gate import candidate_issues
        titles = {row[1] for row in AUTHORED_BATCH_526}
        records = [story for story in catalog(limit=2000) if story["title"] in titles]
        self.assertEqual(len(records), 3)
        missing_scene_art = {
            "The Hedgehog and the Clocktower Echo",
            "The Beaver and the Bridge Lanterns",
            "The Hedgehog and the Clocktower Echo",
        }
        for story in records:
            with self.subTest(title=story["title"]):
                # Match the publisher's Studio-enabled production preflight,
                # regardless of CI runner environment defaults.
                with patch.dict("os.environ", {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
                    issues = candidate_issues(story)
                if story["title"] == "The Hedgehog and the Clocktower Echo":
                    self.assertEqual(len(issues), 1, issues)
                    self.assertTrue(issues[0].startswith(
                        "publication_renderer_incompatible: shot 1:"), issues)
                    self.assertIn(
                        "unsupported animal actor requires verified scene artwork: hedgehog",
                        issues[0],
                    )
                elif story["title"] in missing_scene_art:
                    self.assertTrue(not issues or (
                        len(issues) == 1 and
                        issues[0].startswith("publication_renderer_incompatible:") and
                        "signal_graphic_does_not_depict_narrated_event" in issues[0]
                    ), issues)
                else:
                    self.assertEqual(issues, [])


    def test_december_11_batch_is_duration_ready_and_renderer_compatible(self):
        from astra_v2.creative import script_duration_preflight
        from astra_v2.production_story_gate import candidate_issues
        self.assertEqual(len(AUTHORED_BATCH_DEC11_2026), 3)
        self.assertEqual(len({row[0] for row in AUTHORED_BATCH_DEC11_2026}), 3)
        records = [story for story in catalog(limit=2000)
                   if story["title"] in {row[1] for row in AUTHORED_BATCH_DEC11_2026}]
        self.assertEqual(len(records), 3)
        for story in records:
            with self.subTest(title=story["title"]):
                self.assertEqual(len(story["story_beats"]), 4)
                words = sum(len(beat["speech"].split()) for beat in story["story_beats"])
                self.assertGreaterEqual(words, 154)
                self.assertLessEqual(words, 168)
                self.assertTrue(script_duration_preflight(story))
                self.assertEqual(story["kind"], "authored_causal_story")
                self.assertTrue(story["production_ready"])
                self.assertFalse(publication_rejection(story))
                with patch.dict("os.environ", {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
                    self.assertEqual(candidate_issues(story), [])

    def test_duration_ready_batch_is_registered_and_preflighted(self):
        from astra_v2.creative import script_duration_preflight
        from astra_v2.production_story_gate import candidate_issues
        self.assertEqual(len(AUTHORED_BATCH_DURATION_READY), 3)
        self.assertEqual(len({row[0] for row in AUTHORED_BATCH_DURATION_READY}), 3)
        self.assertEqual(len({row[1].casefold() for row in AUTHORED_BATCH_DURATION_READY}), 3)
        records = [story for story in catalog(limit=2000)
                   if story["title"] in {row[1] for row in AUTHORED_BATCH_DURATION_READY}]
        self.assertEqual(len(records), 3)
        for story in records:
            with self.subTest(title=story["title"]):
                self.assertEqual(len(story["story_beats"]), 4)
                words = sum(len(beat["speech"].split()) for beat in story["story_beats"])
                self.assertGreaterEqual(words, 154)
                self.assertLessEqual(words, 168)
                self.assertTrue(script_duration_preflight(story))
                self.assertEqual(story["kind"], "authored_causal_story")
                self.assertTrue(story["production_ready"])
                self.assertFalse(publication_rejection(story))
                with patch.dict("os.environ", {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
                    self.assertEqual(candidate_issues(story), [])

    def test_authored_inventory_has_distinct_ids(self):
        self.assertEqual(len(PLOTS), 24)
        self.assertEqual(len(REWRITTEN_PLOTS), 55)
        records = catalog(limit=2000)
        self.assertEqual(len(records), len(PILLOW_DUO_PLOTS) + len(PLOTS) + len(REWRITTEN_PLOTS) + len(NEW_AUTHORED_PLOTS) + len(EDITORIAL_OCT2026_PLOTS) + len(CROSSGENRE_DIRECTED_24) + len(AUTHORED_REPLENISHMENT_OCT2026) + len(AUTHORED_BATCH_341) + len(AUTHORED_BATCH_364) + len(AUTHORED_BATCH_407) + len(AUTHORED_BATCH_420) + len(AUTHORED_BATCH_421) + len(AUTHORED_BATCH_422) + len(AUTHORED_BATCH_423) + len(AUTHORED_BATCH_424) + len(AUTHORED_BATCH_473) + len(AUTHORED_BATCH_526) + len(AUTHORED_BATCH_DURATION_READY) + len(AUTHORED_BATCH_RUNWAY_DEC2026) + len(AUTHORED_BATCH_DEC11_2026) + len(AUTHORED_BATCH_DEC19_2026))
        self.assertEqual(len({x["content_id"] for x in records}), len(records))
        self.assertTrue(all(x["production_ready"] for x in records))

    def test_new_replenishment_batch_is_structurally_valid(self):
        self.assertEqual(len(AUTHORED_BATCH_420), 12)
        self.assertEqual(len({row[0] for row in AUTHORED_BATCH_420}), 12)
        self.assertEqual(len({row[1].casefold() for row in AUTHORED_BATCH_420}), 12)
        for key, title, genre, beats in AUTHORED_BATCH_420:
            with self.subTest(story=key):
                self.assertEqual(len(beats), 4)
                self.assertTrue(title.strip() and genre.strip())
                self.assertTrue(all(len(beat) == 4 for beat in beats))
                self.assertTrue(all(len(beat[1].split()) >= 9 for beat in beats))

    def test_batch_421_structure(self):
        self.assertEqual(len(AUTHORED_BATCH_421), 8)
        self.assertEqual(len({x[0] for x in AUTHORED_BATCH_421}), 8)
        for key, title, genre, beats in AUTHORED_BATCH_421:
            self.assertEqual(len(beats), 4)
            self.assertTrue(all(len(beat[1].split()) >= 9 for beat in beats))

    def test_rewritten_story_editorial_structure(self):
        self.assertEqual(len(REWRITTEN_PLOTS), 55)
        keys = [story[0] for story in REWRITTEN_PLOTS]
        titles = [story[1].casefold() for story in REWRITTEN_PLOTS]
        fingerprints = [plot_fingerprint(story[3]) for story in REWRITTEN_PLOTS]
        self.assertEqual(len(set(keys)), 55)
        self.assertEqual(len(set(titles)), 55)
        self.assertEqual(len(set(fingerprints)), 55)
        for key, title, genre, beats in REWRITTEN_PLOTS:
            with self.subTest(story=key):
                self.assertEqual(len(beats), 4)
                self.assertTrue(title.strip() and genre.strip())
                self.assertTrue(all(len(beat) == 4 for beat in beats))
                self.assertTrue(all(all(isinstance(part, str) and part.strip() for part in beat) for beat in beats))
                self.assertTrue(all(len(beat[1].split()) >= 9 for beat in beats))
                self.assertEqual(len({beat[1].casefold() for beat in beats}), 4)

    def test_default_catalog_exposes_full_authored_inventory(self):
        records = catalog()
        self.assertEqual(len(records), len(PILLOW_DUO_PLOTS) + len(PLOTS) + len(REWRITTEN_PLOTS) + len(NEW_AUTHORED_PLOTS) + len(EDITORIAL_OCT2026_PLOTS) + len(CROSSGENRE_DIRECTED_24) + len(AUTHORED_REPLENISHMENT_OCT2026) + len(AUTHORED_BATCH_341) + len(AUTHORED_BATCH_364) + len(AUTHORED_BATCH_407) + len(AUTHORED_BATCH_420) + len(AUTHORED_BATCH_421) + len(AUTHORED_BATCH_422) + len(AUTHORED_BATCH_423) + len(AUTHORED_BATCH_424) + len(AUTHORED_BATCH_473) + len(AUTHORED_BATCH_526) + len(AUTHORED_BATCH_DURATION_READY) + len(AUTHORED_BATCH_RUNWAY_DEC2026) + len(AUTHORED_BATCH_DEC11_2026) + len(AUTHORED_BATCH_DEC19_2026))
        self.assertTrue(all(item["kind"] == "authored_causal_story" for item in records))

    def test_batch_473_structure_and_uniqueness(self):
        self.assertEqual(len(AUTHORED_BATCH_473), 6)
        self.assertEqual(len({row[0] for row in AUTHORED_BATCH_473}), 6)
        self.assertEqual(len({row[1].casefold() for row in AUTHORED_BATCH_473}), 6)
        for key, title, genre, beats in AUTHORED_BATCH_473:
            with self.subTest(story=key):
                self.assertEqual(len(beats), 4)
                self.assertTrue(title.strip() and genre.strip())
                self.assertTrue(all(len(beat) == 4 for beat in beats))
                self.assertTrue(all(len(beat[1].split()) >= 9 for beat in beats))
                self.assertEqual(len({beat[1].casefold() for beat in beats}), 4)
                self.assertGreaterEqual(len({beat[2] for beat in beats}), 3)

    def test_draft_inventory_count_and_unique_titles(self):
        drafts = draft_catalog()
        self.assertEqual(len(drafts), 996)
        self.assertEqual(len({x[0] for x in drafts}), 996)
        self.assertEqual(len({x[1] for x in drafts}), 996)
        self.assertEqual(len({plot_fingerprint(x[3]) for x in drafts}), 996)

    def test_all_draft_causal_arcs_are_problem_specific(self):
        self.assertEqual(len(DRAFT_CAUSAL_ARCS), 20)
        self.assertEqual({row[0] for row in DRAFT_PROBLEMS}, set(DRAFT_CAUSAL_ARCS))
        self.assertTrue(all(len(arcs) == 5 for arcs in DRAFT_CAUSAL_ARCS.values()))
        self.assertEqual(len({pair for arcs in DRAFT_CAUSAL_ARCS.values()
                              for pair in arcs}), 100)
        for key, title, genre, beats in draft_catalog():
            with self.subTest(key=key):
                self.assertEqual(len(beats), 4)
                self.assertTrue(all(len(beat[1].split()) >= 9 for beat in beats))

    def test_drafts_are_not_publication_ready(self):
        records = catalog(limit=2000, include_drafts=True)
        drafts = [x for x in records if x["kind"] == "unreviewed_causal_draft"]
        self.assertEqual(len(drafts), 996)
        self.assertTrue(all(not x["production_ready"] for x in drafts))
        self.assertEqual(len({x["content_id"] for x in records}), len(records))

    def test_editorial_screen_requires_rewrite(self):
        screened = editorial_screen()
        queue = screened["rewrite_queue"]
        rejected = screened["rejected"]
        self.assertEqual(len(queue), 55)
        self.assertEqual(len(rejected), 941)
        self.assertEqual(len({row[0] for row in queue}), len(queue))
        self.assertTrue(all(row[0].startswith("badger-") for row in queue))
        self.assertTrue(all(reason in ("causal_mismatch", "character_swap_duplicate") for _, reason in rejected))

    def test_publication_gate_blocks_unreviewed_drafts(self):
        drafts = [item for item in catalog(limit=2000, include_drafts=True)
                  if item["kind"] == "unreviewed_causal_draft"]
        self.assertEqual(len(drafts), 996)
        self.assertTrue(all(publication_rejection(item) == "unreviewed_causal_draft"
                            for item in drafts))
        ready = [item for item in catalog(limit=2000) if item["production_ready"]]
        # Authored/editorial readiness is not verified visual readiness.
        # Some scenes correctly fail closed until scene-matched artwork is
        # approved. Never require the gate to accept unsuitable visuals.
        reasons = [publication_rejection(item) for item in ready]
        self.assertTrue(any(reason is None for reason in reasons))
        self.assertTrue(all(reason is None or reason.startswith(
            "renderer_incompatible:") for reason in reasons), reasons)

    def test_history_excludes_draft(self):
        first = catalog(limit=2000, include_drafts=True)[-1]
        later = catalog(limit=2000, include_drafts=True, history=[first])
        self.assertNotIn(first["content_id"], {x["content_id"] for x in later})


    def test_runway_inventory_excludes_used_ids_and_titles(self):
        history = [
            {"content_id": "used-id", "title": "Used Title"},
        ]
        stories = [
            {"content_id": "used-id", "title": "Fresh title"},
            {"content_id": "fresh-id", "title": "Used Title"},
            {"content_id": "new-id", "title": "Fresh story"},
            {"content_id": "new-id", "title": "Second title for same ID"},
        ]
        with patch("astra_v2.story_inventory.load_history", return_value=history), \\
             patch("astra_v2.story_inventory.catalog", return_value=stories), \\
             patch("astra_v2.story_inventory.candidate_issues", return_value=[]):
            result = story_inventory("publisher.json", "stories.json")

        self.assertEqual(result["eligible_after_history_and_editorial"], 1)
        self.assertEqual(result["eligible_content_ids"], ["new-id"])
        self.assertEqual(result["block_reasons"]["already_used_content_id"], 2)
        self.assertEqual(result["block_reasons"]["already_used_title"], 1)


if __name__ == "__main__":
    unittest.main()
