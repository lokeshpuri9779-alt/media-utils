"""Tests for the opt-in local visual asset compositor."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from astra_v2.visual_artifact_backdrop import apply_pack_background, _cached_pack_background, analyze_story_scene


class AssetPackCompositorTests(unittest.TestCase):
    def test_explicit_scene_context_precedes_narration(self):
        for field in ("scene_environment", "scene_location", "setting", "visual_intent"):
            decision = analyze_story_scene({field: "A forest clearing", "speech": "The train arrived."})
            self.assertEqual(decision["scene"], "forest")
            self.assertEqual(decision["source_field"], field)

    def test_space_station_narration_does_not_select_railway_art(self):
        # Both published ISS videos used railway backdrops when speech said
        # "station" even though the story was about orbital flight.
        decision = analyze_story_scene({
            "speech": "The station circles Earth every ninety minutes.",
            "story_title": "ISS Orbital Speed",
        })
        self.assertEqual(decision["scene"], "space")
        self.assertEqual(decision["source_field"], "story_title")
        self.assertEqual(decision["matched_term"], "iss")

        space = analyze_story_scene({"speech": "The International Space Station orbits Earth."})
        self.assertEqual(space["scene"], "space")

    def test_rail_station_keeps_railway_and_ambiguous_station_stays_unresolved(self):
        for speech in ("The train station was crowded.", "A railway station opened."):
            with self.subTest(speech=speech):
                self.assertEqual(analyze_story_scene({"speech": speech})["scene"], "railway")
        ambiguous = analyze_story_scene({"speech": "The station clock was broken."})
        self.assertIsNone(ambiguous["scene"])
        self.assertTrue(ambiguous["needs_background"])

    def test_unknown_context_does_not_force_unrelated_art(self):
        decision = analyze_story_scene({"setting": "An unspecified place",
                                        "speech": "The otter found three rocks."})
        self.assertIsNone(decision["scene"])
        self.assertTrue(decision["needs_background"])

    def test_title_location_used_only_when_shot_has_no_location(self):
        decision = analyze_story_scene({"story_title": "The Midnight Railway Courier",
                                        "speech": "The envelope was missing."})
        self.assertEqual(decision["scene"], "railway")
        self.assertEqual(decision["source_field"], "story_title")
        priority = analyze_story_scene({"story_title": "The Midnight Railway Courier",
                                        "visual": "A forest clearing"})
        self.assertEqual(priority["scene"], "forest")

    def test_abstract_title_remains_unresolved(self):
        decision = analyze_story_scene({"story_title": "The Rabbit and the Missing Finale",
                                        "speech": "The rabbit waited."})
        self.assertIsNone(decision["scene"])

    def test_story_shots_use_distinct_but_stable_verified_backgrounds(self):
        from astra_v2.visual_artifact_backdrop import _cached_pack_background
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"art").mkdir()
            (root/"art"/"manifest.json").write_text('{"assets":[]}')
            candidates=[]
            for number in range(8):
                name=f"observatory-{number}.png"
                Image.new("RGB",(100,180),(number*25,60,105)).save(root/"art"/name)
                candidates.append({"id":str(number),"path":"art/"+name})
            with (patch("astra_v2.quality_asset_selector.select_assets", return_value=candidates),
                 patch.dict(os.environ, {"ASTRA_ASSET_PACK_ENABLED":"1",
                                        "ASTRA_ASSET_PACK_IMMUTABLE":"1"})):
                _cached_pack_background.cache_clear()
                def selected(shot_number):
                    return _cached_pack_background(str(root),"observatory","season-1",
                                                   "shorts",(100,180),shot_number)[1]["id"]
                picks=[selected(i) for i in range(1,5)]
                self.assertEqual(len(set(picks)),4,
                                 "Consecutive story shots reused one background")
                self.assertEqual(picks,[selected(i) for i in range(1,5)])

    def test_repeated_scene_occurrences_rotate_two_approved_candidates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art").mkdir()
            candidates = []
            for number in range(2):
                name = f"observatory-{number}.png"
                Image.new("RGB", (100, 180), (number * 100, 60, 105)).save(root / "art" / name)
                candidates.append({"id": str(number), "path": "art/" + name})
            with patch("astra_v2.quality_asset_selector.select_assets",
                       return_value=candidates), patch.dict(
                os.environ, {"ASTRA_ASSET_PACK_ENABLED": "1",
                             "ASTRA_ASSET_PACK_IMMUTABLE": "1"}
            ):
                _cached_pack_background.cache_clear()
                def selected(occurrence):
                    return _cached_pack_background(
                        str(root), "observatory", "season-1", "shorts",
                        (100, 180), 3, occurrence
                    )[1]["id"]
                first = selected(0)
                second = selected(1)
                self.assertNotEqual(first, second)
                self.assertEqual([selected(0), selected(1)], [first, second])
                _cached_pack_background.cache_clear()

    def test_studio_renderer_uses_scene_occurrence_not_absolute_shot_number(self):
        source = (Path(__file__).resolve().parents[1] / "studio_renderer.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("scene_occurrence", source)
        self.assertIn("selection_index=scene_occurrence", source)

    def test_observatory_uses_graphic_novel_derivatives_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art").mkdir()
            image_path = root / "art" / "background.png"
            Image.new("RGB", (100, 180), (35, 55, 75)).save(image_path)
            candidates = [{"id": "illustrated-observatory", "path": "art/background.png"}]
            with patch("astra_v2.quality_asset_selector.select_assets",
                       return_value=candidates) as selector, patch.dict(
                os.environ, {"ASTRA_ASSET_PACK_ENABLED": "1",
                             "ASTRA_ASSET_PACK_IMMUTABLE": "1"}
            ):
                _cached_pack_background.cache_clear()
                _cached_pack_background(str(root), "observatory", "style-test",
                                        "shorts", (100, 180), 0)
                self.assertEqual(selector.call_args.kwargs["style"],
                                 "graphic-novel-illustration")
                _cached_pack_background.cache_clear()
                _cached_pack_background(str(root), "forest", "style-test",
                                        "shorts", (100, 180), 0)
                self.assertIsNone(selector.call_args.kwargs["style"])
                _cached_pack_background.cache_clear()

    def test_observatory_falls_back_to_approved_scene_art_when_style_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art").mkdir()
            image_path = root / "art" / "observatory.png"
            Image.new("RGB", (100, 180), (35, 55, 75)).save(image_path)
            candidates = [{"id": "approved-observatory", "path": "art/observatory.png"}]
            with patch("astra_v2.quality_asset_selector.select_assets",
                       side_effect=[[], candidates]) as selector, patch.dict(
                os.environ, {"ASTRA_ASSET_PACK_ENABLED": "1",
                             "ASTRA_ASSET_PACK_IMMUTABLE": "1"}
            ):
                _cached_pack_background.cache_clear()
                result = _cached_pack_background(
                    str(root), "observatory", "fallback-test", "shorts",
                    (100, 180), 1
                )
                self.assertIsNotNone(result)
                self.assertEqual(result[1]["id"], "approved-observatory")
                self.assertEqual(selector.call_count, 2)
                self.assertEqual(selector.call_args_list[0].kwargs["style"],
                                 "graphic-novel-illustration")
                self.assertIsNone(selector.call_args_list[1].kwargs["style"])
                _cached_pack_background.cache_clear()

    def test_short_and_long_keep_output_dimensions(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"art").mkdir()
            entries=[]
            for kind, dimensions in (("shorts",(540,960)),("long",(1280,720))):
                path=root/"art"/(kind+".png")
                Image.new("RGB",dimensions,(200,90,50)).save(path)
                entries.append({"id":kind,"path":"art/"+path.name,
                    "kind":"background","status":"approved","license":"original",
                    "source":"test generated","artist":"ASTRA test",
                    "tags":["forest",kind]})
            (root/"art"/"manifest.json").write_text(json.dumps({"assets":entries}))
            for fmt, size in (("shorts",(1080,1920)),("long",(1920,1080))):
                frame=Image.new("RGB",size,(0,0,0))
                result=apply_pack_background(frame,{"story_environment":"forest"},
                    "stable-scene",root=root,video_format=fmt)
                self.assertEqual(result.size,size)
                self.assertNotEqual(result.getpixel((size[0]//2,size[1]//2)),(0,0,0))
            info_before=_cached_pack_background.cache_info()
            # This assertion tests mutable-pack cache bypass. Pin its mode
            # explicitly even when the containing workflow audits immutable packs.
            with patch.dict(os.environ, {"ASTRA_ASSET_PACK_IMMUTABLE":"0"}):
                apply_pack_background(Image.new("RGB",(1080,1920)),{"story_environment":"forest"},
                                      "stable-scene",root=root,video_format="shorts")
            info_after=_cached_pack_background.cache_info()
            # Mutable packs deliberately bypass decoded-image caching.
            self.assertEqual(info_after.hits,info_before.hits)
            untouched=Image.new("RGB",(1080,1920),(0,0,0))
            self.assertEqual(apply_pack_background(untouched,{"story_environment":"unknown"},
                "stable",root=root).getpixel((500,500)),(0,0,0))

if __name__=="__main__":
    unittest.main()
