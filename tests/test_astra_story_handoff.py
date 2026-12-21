"""Real Studio/publisher metadata round-trip without encoding or uploads."""
from __future__ import annotations

import json
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.anthology_stories import catalog as anthology_catalog
from astra_v2.publication_quality import publication_rejection
from astra_v2.story_handoff import approved_story_context
from astra_v2.preload_queue import prepare


# Fast CI intentionally runs without the media runtime; the dedicated
# readiness workflow installs these pinned dependencies and executes both
# publication-gate tests against the real Studio renderer.
STUDIO_DEPS_AVAILABLE = all(importlib.util.find_spec(name) is not None
                            for name in ("PIL", "numpy", "httpx", "imageio_ffmpeg"))


class StoryHandoffTests(unittest.TestCase):
    @staticmethod
    def _story():
        return next(story for story in anthology_catalog()
                    if story["title"] == "The Fox and the Stuck Garden Gate")

    def test_prop_condition_metadata_survives_handoff(self):
        source = {
            "story_beats": [
                {"speech": "The parcel was broken.", "visual": "parcel",
                 "story_prop": "parcel", "story_prop_id": "parcel-1",
                 "story_prop_state": "damaged", "story_prop_owner": None,
                 "story_prop_repair_transition": False},
                {"speech": "Mara repaired the parcel.", "visual": "parcel",
                 "story_prop": "parcel", "story_prop_id": "parcel-1",
                 "story_prop_state": "repaired", "story_prop_owner": "mara",
                 "story_prop_repair_transition": True},
            ]
        }
        handoff = approved_story_context(source)
        self.assertEqual(handoff["story_beats"], source["story_beats"])
        self.assertEqual(handoff["story_beats"][0]["story_prop_state"], "damaged")
        self.assertEqual(handoff["story_beats"][1]["story_prop_state"], "repaired")
        self.assertTrue(handoff["story_beats"][1]["story_prop_repair_transition"])
        handoff["story_beats"][1]["story_prop_state"] = "damaged"
        self.assertEqual(source["story_beats"][1]["story_prop_state"], "repaired")

    def test_beats_preserved_without_inventing_a_visual(self):
        source = self._story()
        handoff = approved_story_context(source)
        self.assertEqual(handoff["story_beats"], source["story_beats"])
        self.assertTrue(all(beat.get("speech") and beat.get("visual")
                            for beat in handoff["story_beats"]))
        handoff["story_beats"][0]["visual"] = ""
        self.assertTrue(source["story_beats"][0]["visual"],
                        "Handoff should never mutate the approved source")

    def test_seven_scene_review_candidate_survives_handoff_without_promotion(self):
        source = json.loads(Path("tests/fixtures/performance_short_preview.json").read_text(encoding="utf-8"))
        source.update({
            "performance_validation": {"valid": True, "duration_seconds": 55.5},
            "visual_duration_seconds": 55.5,
            "plot_fingerprint": "a" * 64,
            "story_beats": [{"speech": "A clear scene action unfolds.", "visual": "fox"} for _ in range(7)],
        })
        handoff = approved_story_context(source)
        for field in ("format_profile", "premise", "character_bible", "performance_scenes",
                      "performance_scorecard", "performance_hard_failures",
                      "performance_validation", "visual_duration_seconds",
                      "plot_fingerprint", "story_beats"):
            self.assertEqual(handoff[field], source[field], field)
        self.assertFalse(handoff["approved"])
        self.assertFalse(handoff["production_ready"])
        self.assertFalse(handoff["eligible_for_automatic_publishing"])
        self.assertFalse(handoff["published"])
        self.assertEqual(len(handoff["performance_scenes"]), 7)
        handoff["performance_scenes"][0]["visual_prompt"] = "mutated copy only"
        self.assertNotEqual(handoff["performance_scenes"][0]["visual_prompt"],
                            source["performance_scenes"][0]["visual_prompt"])

    @unittest.skipUnless(STUDIO_DEPS_AVAILABLE, "Studio dependencies checked in readiness CI")
    @patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"})
    def test_seven_scene_candidate_builds_real_studio_plan_without_approval(self):
        from studio_renderer import make_plan
        source = json.loads(Path("tests/fixtures/performance_short_preview.json").read_text(encoding="utf-8"))
        source["performance_validation"] = {"valid": True, "duration_seconds": 55.5}
        source["visual_duration_seconds"] = 31.5
        plan = make_plan(dict(source))
        self.assertEqual(len(plan), 7)
        self.assertEqual([shot.get("performance_role") for shot in plan],
                         ["hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff"])
        self.assertEqual([shot.get("story_prop") for shot in plan],
                         ["lantern", "lantern", "key", "key", "box", "key", "box"])
        self.assertFalse(source["approved"])
        self.assertFalse(source["production_ready"])
        self.assertFalse(source["eligible_for_automatic_publishing"])
        self.assertFalse(source["published"])

    @unittest.skipUnless(STUDIO_DEPS_AVAILABLE, "Studio dependencies checked in readiness CI")
    @patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"})
    def test_real_story_survives_serialized_archive_and_publisher_gate(self):
        source = self._story()
        candidate = {
            "content_id": source["content_id"], "title": source["title"],
            "genre": source["genre"], "description": "Original reviewed fictional story",
            "synthetic": True, "format": "short", "renderer": "studio-7.3.1",
            "caption_qa": {
                "status": "pass", "burned_in": True,
                "scene_count": len(source["story_beats"]),
                "covered_scenes": len(source["story_beats"]),
                "covered_words": 40,
            },
            **approved_story_context(source),
        }
        self.assertIsNone(publication_rejection(candidate))
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "render.mp4"
            video.write_bytes(b"synthetic-test-data-not-real-mp4")
            with patch("astra_v2.creative.inspect_video", return_value={"seconds": 15.23}):
                archive = prepare(video, candidate)
            restored = json.loads((archive / "candidate.json").read_text(encoding="utf-8"))
            self.assertEqual(restored["story_beats"], source["story_beats"])
            self.assertEqual(restored["kind"], source["kind"])
            self.assertEqual(restored["production_ready"], True)
            self.assertEqual(restored["question"], source["question"])
            self.assertEqual(restored["answer"], source["answer"])
            self.assertEqual(restored["caption_qa"]["status"], "pass")
            self.assertTrue(restored["caption_qa"]["burned_in"])
            self.assertIsNone(publication_rejection(restored),
                              "Publisher should revalidate the exact original scenes")


    @unittest.skipUnless(STUDIO_DEPS_AVAILABLE, "Studio dependencies checked in readiness CI")
    @patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"})
    def test_unsupported_multi_actor_anthology_story_stays_rejected(self):
        source = next(story for story in anthology_catalog()
                      if story["title"] == "The Otter's Floating Library")
        candidate = {
            "content_id": source["content_id"], "title": source["title"],
            "genre": "fiction", "production_ready": True,
            **approved_story_context(source),
        }
        rejection = publication_rejection(candidate)
        self.assertIsNotNone(rejection)
        self.assertIn("renderer_incompatible:", rejection)


    @unittest.skipUnless(STUDIO_DEPS_AVAILABLE, "Studio dependencies checked in readiness CI")
    @patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"})
    def test_dropped_visual_stays_rejected(self):
        source = self._story()
        candidate = {
            "content_id": source["content_id"], "title": source["title"],
            "genre": "fiction", **approved_story_context(source),
        }
        candidate["story_beats"][1].pop("visual")
        rejection = publication_rejection(candidate)
        self.assertIsNotNone(rejection)
        self.assertIn("renderer_incompatible:", rejection)


if __name__ == "__main__":
    unittest.main()
