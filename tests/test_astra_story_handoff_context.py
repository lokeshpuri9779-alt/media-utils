"""Focused, dependency-light tests for renderer metadata handoff."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from astra_v2 import preload_queue

from astra_v2.story_handoff import approved_story_context


class StoryHandoffPropContextTests(unittest.TestCase):
    def test_condition_and_repair_transition_survive_handoff(self):
        story = {
            "story_beats": [
                {
                    "speech": "The parcel was broken.",
                    "visual": "parcel",
                    "story_prop": "parcel",
                    "story_prop_id": "parcel-1",
                    "story_prop_state": "damaged",
                    "story_prop_owner": None,
                },
                {
                    "speech": "Mara repaired the parcel.",
                    "visual": "parcel",
                    "story_prop": "parcel",
                    "story_prop_id": "parcel-1",
                    "story_prop_state": "repaired",
                    "story_prop_repair_transition": True,
                    "story_prop_owner": "mara",
                },
            ]
        }
        result = approved_story_context(story)
        self.assertEqual(result["story_beats"], story["story_beats"])
        self.assertEqual(result["story_beats"][0]["story_prop_state"], "damaged")
        self.assertEqual(result["story_beats"][1]["story_prop_state"], "repaired")
        self.assertTrue(result["story_beats"][1]["story_prop_repair_transition"])
        # The preload artifact stores candidate context as JSON; verify the
        # reviewed state survives that exact serialization boundary too.
        packaged = json.loads(json.dumps(result))
        self.assertEqual(packaged["story_beats"][0]["story_prop_state"], "damaged")
        self.assertEqual(packaged["story_beats"][1]["story_prop_state"], "repaired")
        self.assertTrue(packaged["story_beats"][1]["story_prop_repair_transition"])
        result["story_beats"][1]["story_prop_state"] = "damaged"
        self.assertEqual(story["story_beats"][1]["story_prop_state"], "repaired")


class PreloadPublisherPropHandoffTests(unittest.TestCase):
    def test_prop_context_survives_prepare_and_queue_take(self):
        video_bytes = b"verified-test-video-bytes"
        candidate = {
            "content_id": "prop-handoff-integration",
            "title": "The Repaired Parcel",
            "description": "A short story about repairing a parcel.",
            "synthetic": True,
            "genre": "nonfiction",
            "format": "short",
            "renderer": "studio-7.3.1",
            "caption_qa": {
                "status": "pass", "burned_in": True,
                "covered_scenes": 2, "scene_count": 2, "covered_words": 8,
            },
            "story_beats": [
                {"speech": "The parcel was broken.", "visual": "parcel",
                 "story_prop": "parcel", "story_prop_id": "parcel-1",
                 "story_prop_state": "damaged", "story_prop_owner": None},
                {"speech": "Mara repaired the parcel.", "visual": "parcel",
                 "story_prop": "parcel", "story_prop_id": "parcel-1",
                 "story_prop_state": "repaired",
                 "story_prop_repair_transition": True,
                 "story_prop_owner": "mara"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            source_video = Path(tmp) / "source.mp4"
            source_video.write_bytes(video_bytes)
            with patch("astra_v2.creative.inspect_video", return_value={"valid": True}), \\
                 patch("astra_v2.publication_quality.publication_rejection", return_value=None):
                package = preload_queue.prepare(source_video, candidate)

            archive_bytes = Path(tmp) / "artifact.zip"
            with zipfile.ZipFile(archive_bytes, "w") as archive:
                archive.write(package / "candidate.json", "candidate.json")
                archive.write(package / "video.mp4", "video.mp4")

            def fake_download(args, **kwargs):
                kwargs["stdout"].write(archive_bytes.read_bytes())
                return SimpleNamespace(returncode=0)

            output = Path(tmp) / "selected.mp4"
            artifact = {
                "id": 321, "name": "astra-preloaded-prop-handoff-integration",
                "expired": False,
                "workflow_run": {"id": 654, "head_branch": "main"},
            }
            with patch.object(preload_queue, "artifacts", return_value=[artifact]), \\
                 patch.object(preload_queue, "_api", return_value={
                     "conclusion": "success", "head_branch": "main",
                     "name": "ASTRA V2 - Preload Approved Videos",
                 }), \\
                 patch.object(preload_queue.subprocess, "run", side_effect=fake_download), \\
                 patch.object(preload_queue, "_review_preloaded_candidate", return_value=True), \\
                 patch("astra_v2.creative.inspect_video", return_value={"valid": True}), \\
                 patch("astra_v2.creative.publisher_history_ids", return_value=set()), \\
                 patch("astra_v2.shorts_novelty.is_near_duplicate", return_value=False), \\
                 patch("astra_v2.control.read_json", return_value={}), \\
                 patch("astra_v2.control.state_for_day", return_value={"published": {}}), \\
                 patch("astra_v2.publication_quality.publication_rejection", return_value=None):
                selected = preload_queue.take(set(), set(), output, allow_long=False)

            self.assertEqual(output.read_bytes(), video_bytes)
            self.assertEqual(selected["story_beats"][0]["story_prop_state"], "damaged")
            self.assertEqual(selected["story_beats"][1]["story_prop_state"], "repaired")
            self.assertTrue(selected["story_beats"][1]["story_prop_repair_transition"])
            self.assertEqual(selected["story_beats"][1]["story_prop_owner"], "mara")
            self.assertEqual(selected["queue_artifact_id"], 321)


if __name__ == "__main__":
    unittest.main()
