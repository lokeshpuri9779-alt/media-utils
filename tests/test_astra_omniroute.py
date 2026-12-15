import os
import unittest
from unittest.mock import patch
from astra_v2 import omniroute, omniroute_gemini


class OmniRouteTests(unittest.TestCase):
    def test_subject_validation_does_not_import_pillow_or_renderer(self):
        import sys
        from astra_v2.openai_creative import visual_subject_matches
        with patch.dict(sys.modules, {"PIL": None}):
            self.assertTrue(visual_subject_matches(
                "fox", "A fox walks beside a forest stream."
            ))

    def test_all_story_providers_receive_real_scene_taxonomy_guidance(self):
        self.assertIn("background TAXONOMY", omniroute.PROMPT)
        self.assertIn("Do NOT mislabel grassland", omniroute.PROMPT)
        self.assertIn("story_environment", omniroute.PROMPT)
        self.assertIn("three genuinely different shots", omniroute.PROMPT)
        self.assertIn("The currently reusable simple props are:", omniroute.PROMPT)
        self.assertIn("one supported pose per beat", omniroute.PROMPT)
        self.assertIn("Each visual_prompt must start by naming its primary animal species", omniroute.PROMPT)
        self.assertIn("independent editorial, artwork, and publisher gates", omniroute.PROMPT)

    def test_all_provider_prompts_require_fast_suspense_and_fuller_narration(self):
        self.assertIn("cold-open", omniroute.PROMPT)
        self.assertIn("no fixed per-beat or total word target", omniroute.PROMPT)
        self.assertIn("fair but surprising", omniroute.PROMPT)
        self.assertIn("consequence of each beat must directly cause the next beat", omniroute.PROMPT)
        self.assertIn("seed the twist clue before revealing it", omniroute.PROMPT)
        self.assertIn("rather than coincidence or a new object", omniroute.PROMPT)
        self.assertIn("consequence of each beat must directly cause the next beat's action", omniroute.PROMPT)
        self.assertIn("seed the twist clue before revealing it", omniroute.PROMPT)
        self.assertIn("rather than coincidence or a new object", omniroute.PROMPT)

    def test_prompts_require_dialogue_cliffhangers_and_grounded_sound(self):
        self.assertIn("character dialogue when it strengthens the scene; it is optional", omniroute.PROMPT)
        self.assertIn("stable personality trait", omniroute.PROMPT)
        self.assertIn("one immediate want", omniroute.PROMPT)
        self.assertIn("one pressure-triggered flaw", omniroute.PROMPT)
        self.assertIn("recognizable decision-making habit", omniroute.PROMPT)
        self.assertIn("what they avoid saying", omniroute.PROMPT)
        self.assertIn("generic inspirational lines and repeated catchphrases", omniroute.PROMPT)
        self.assertIn("change the relationship, reveal a motive or force a choice", omniroute.PROMPT)
        self.assertIn("distinct speech signature", omniroute.PROMPT)
        self.assertIn("distinguishable without dialogue tags", omniroute.PROMPT)
        self.assertIn("force a choice", omniroute.PROMPT)
        self.assertIn("speech signatures and relationships consistent", omniroute.PROMPT)
        self.assertIn("scene-ending questions", omniroute.PROMPT)
        self.assertIn("2-24 cinematic story beats", omniroute.PROMPT)
        self.assertNotIn("four cinematic story beats", omniroute.PROMPT)
        self.assertIn("sound cues only when caused by visible action", omniroute.PROMPT)

    def test_generated_story_reports_length_without_rejecting_style_choices(self):
        from astra_v2.story_pacing import validate_generated_story
        beats = [{"speech": " ".join(["word"] * 40) + (" only then" if i < 2 else ".")}
                 for i in range(4)]
        beats[2]["speech"] = '"Stay close!" ' + beats[2]["speech"]
        result = validate_generated_story(beats)
        self.assertEqual(result["word_count"], 166)
        self.assertEqual(result["dialogue_beat_count"], 1)
        self.assertEqual(result["cliffhanger_beat_count"], 2)
        self.assertFalse(result["approval"])
        without_dialogue = [{"speech": "A concise beat."} for _ in range(4)]
        result = validate_generated_story(without_dialogue)
        self.assertEqual(result["word_count"], 12)
        self.assertIn("consider_character_dialogue", result["editorial_findings"])
        self.assertIn("consider_stronger_scene_hooks", result["editorial_findings"])

    def test_adaptive_story_scene_counts_are_supported(self):
        from astra_v2.story_pacing import validate_generated_story
        self.assertIn("adaptive 2-24 scene count", validate_generated_story.__doc__)
        base = [
            {"speech": "A fox finds a silver key beside the forest stream.",
             "visual": "fox", "visual_prompt": "A fox studies a silver key beside a forest stream.",
             "story_environment": "forest"},
            {"speech": "The fox follows a trail toward an old forest clearing.",
             "visual": "fox", "visual_prompt": "A fox follows a trail through the forest clearing.",
             "story_environment": "forest"},
            {"speech": "An owl spots a hidden mark beneath a branch in the forest.",
             "visual": "owl", "visual_prompt": "An owl examines a mark beneath a forest branch.",
             "story_environment": "forest"},
            {"speech": "The fox returns the key to its owner before the rain.",
             "visual": "fox", "visual_prompt": "A fox returns a key beside a forest nest.",
             "story_environment": "forest"},
        ]
        for count in (2, 3, 5, 7, 10, 24):
            beats = [{**base[index % 4], "speech": f"Scene {index} has its own narration."}
                     for index in range(count)]
            beats[0]["story_beat"] = "reveal"
            beats[-1]["story_beat"] = "payoff"
            from astra_v2.story_pacing import validate_generated_story
            self.assertEqual(validate_generated_story(beats)["beat_word_counts"],
                             [6] * count)
            omniroute.validate_beat_quality(beats)
        for count in (1, 25):
            with self.assertRaises(ValueError):
                validate_generated_story([{"speech": "A scene."}] * count)

    def test_duration_preflight_accepts_short_and_long_scripts(self):
        from astra_v2.creative import script_duration_preflight
        good = {"story_beats": [{"speech": " ".join(["word"] * 40)} for _ in range(4)]}
        short = {"story_beats": [{"speech": " ".join(["word"] * 20)} for _ in range(4)]}
        too_long = {"story_beats": [{"speech": " ".join(["word"] * 43)} for _ in range(4)]}
        self.assertTrue(script_duration_preflight(good))
        self.assertTrue(script_duration_preflight(short))
        self.assertTrue(script_duration_preflight(too_long))

    def test_story_quality_requires_scene_and_subject_consistency(self):
        beats = [
            {"speech": "A curious fox discovers a bright blue feather beside the old forest stream.",
             "visual": "fox", "visual_prompt": "A curious fox studies a bright blue feather beside a forest stream.",
             "story_environment": "forest"},
            {"speech": "The fox follows the feather trail toward a quiet mossy clearing nearby.",
             "visual": "fox", "visual_prompt": "The fox follows a feather trail through the forest clearing.",
             "story_environment": "forest"},
            {"speech": "An owl notices the feather caught safely inside a low hanging branch.",
             "visual": "owl", "visual_prompt": "An owl looks at a blue feather caught in a low branch in the forest.",
             "story_environment": "forest"},
            {"speech": "The fox returns the feather to its nest before the evening rain arrives.",
             "visual": "fox", "visual_prompt": "A fox places the blue feather beside a nest in the forest.",
             "story_environment": "forest"},
        ]
        omniroute.validate_beat_quality(beats)
        unique = []
        for beat, visual, original in zip(
                beats, ("fox", "owl", "dog", "rabbit"),
                ("fox", "fox", "owl", "fox")):
            unique.append({**beat, "visual": visual,
                           "visual_prompt": beat["visual_prompt"].replace(original, visual)})
        with self.assertRaisesRegex(ValueError, "at most two animal"):
            omniroute.validate_beat_quality(unique)
        with self.assertRaisesRegex(ValueError, "does not match"):
            omniroute.validate_beat_quality([{**beat, "visual": "owl"}
                if index == 0 else beat for index, beat in enumerate(beats)])
        third_species = [{**beat, "speech": beat["speech"] + " A rabbit watches nearby."}
                         if index == 0 else beat for index, beat in enumerate(beats)]
        with self.assertRaisesRegex(ValueError, "third animal species"):
            omniroute.validate_beat_quality(third_species)
        with self.assertRaisesRegex(ValueError, "story_environment"):
            omniroute.validate_beat_quality([{**beat, "story_environment": "unknown"}
                if index == 0 else beat for index, beat in enumerate(beats)])
        with self.assertRaisesRegex(ValueError, "must appear in visual_prompt"):
            omniroute.validate_beat_quality([{**beat, "story_environment": "city"}
                if index == 0 else beat for index, beat in enumerate(beats)])
        omniroute.validate_beat_quality([{**beat, "speech": "Short."}
            if index == 0 else beat for index, beat in enumerate(beats)])

    def test_gemini_scene_token_is_repaired_without_changing_natural_prompt(self):
        beat = {"story_environment": "forest",
                "visual_prompt": "A fox studies a glowing seed beside a quiet stream."}
        original = beat["visual_prompt"]
        omniroute_gemini._ensure_environment_token(beat)
        self.assertIn(original, beat["visual_prompt"])
        self.assertIn("Environment tag: forest.", beat["visual_prompt"])
        omniroute.validate_beat_quality([
            {"speech": "A curious fox follows the bright seed into the quiet forest clearing.",
             "visual": "fox", "visual_prompt": beat["visual_prompt"],
             "story_environment": "forest"},
            {"speech": "The fox finds the seed resting beneath a fern in the forest today.",
             "visual": "fox", "visual_prompt": "A fox finds a seed beneath a fern in the forest.",
             "story_environment": "forest"},
            {"speech": "An owl watches the seed glow softly among the forest roots nearby.",
             "visual": "owl", "visual_prompt": "An owl watches a glowing seed among forest roots.",
             "story_environment": "forest"},
            {"speech": "The fox returns the seed to the forest floor before dawn today.",
             "visual": "fox", "visual_prompt": "A fox places the seed on the forest floor.",
             "story_environment": "forest"},
        ])

    def test_gemini_scene_token_repair_rejects_conflicting_environment(self):
        beat = {"story_environment": "forest",
                "visual_prompt": "A fox crosses a busy city street beside tall buildings."}
        with self.assertRaisesRegex(ValueError, "conflicts with story_environment"):
            omniroute_gemini._ensure_environment_token(beat)

    def test_gemini_scene_token_repair_is_idempotent(self):
        beat = {"story_environment": "forest",
                "visual_prompt": "A fox waits quietly in the forest."}
        original = beat["visual_prompt"]
        omniroute_gemini._ensure_environment_token(beat)
        self.assertEqual(beat["visual_prompt"], original)

    def test_disabled_without_provider_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(omniroute.enabled())
            self.assertIsNone(omniroute.generate(set(), set()))

    def test_openrouter_free_request_uses_explicit_zero_cost_model(self):
        import json
        captured = {}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({"choices": [{"message": {
                    "content": [{"type": "text", "text": '{"title":"A Quiet Forest","beats":[]}'}]
                }}]}).encode()
        def fake_urlopen(request, timeout):
            captured["body"] = json.loads(request.data.decode())
            return Response()
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test"}, clear=True):
            with patch("astra_v2.omniroute.urllib.request.urlopen", side_effect=fake_urlopen):
                data = omniroute._openai_compatible(
                    "OpenRouter", "https://example.invalid/chat/completions",
                    "openrouter/free", "OPENROUTER_API_KEY", set())
        self.assertEqual(data["title"], "A Quiet Forest")
        self.assertEqual(captured["body"]["model"], "openrouter/free")
        self.assertEqual(captured["body"]["response_format"], {"type": "json_object"})
        self.assertEqual(captured["body"]["reasoning"], {"enabled": False})
        self.assertEqual(captured["body"]["max_tokens"], 4096)

    def test_openrouter_environment_tag_failure_gets_one_bounded_correction_attempt(self):
        data = {"title": "A Quiet Forest", "beats": []}
        with patch.dict(os.environ, {
            "ASTRA_OPENROUTER_ENABLED": "1", "OPENROUTER_API_KEY": "test",
            "ASTRA_OMNIROUTE_ORDER": "openrouter",
            "ASTRA_OPENROUTER_MODEL": "openrouter/free",
        }, clear=True):
            with patch("astra_v2.omniroute._openai_compatible", return_value=data) as request:
                with patch("astra_v2.omniroute._validate",
                           side_effect=[ValueError("OpenRouter story_environment must appear in visual_prompt"),
                                        {"title": "validated"}]):
                    result = omniroute.generate(set(), set())
        self.assertEqual(result, {"title": "validated"})
        self.assertEqual(request.call_count, 2)
        correction = request.call_args_list[1].kwargs["retry_guidance"]
        self.assertIn("Environment tag: <story_environment>", correction)
        self.assertIn("Never use human actors", correction)
        self.assertIn("unsupported interactions", correction)

    def test_openrouter_missing_visual_prompt_gets_bounded_correction_attempt(self):
        data = {"title": "A Quiet Forest", "beats": []}
        with patch.dict(os.environ, {
            "ASTRA_OPENROUTER_ENABLED": "1", "OPENROUTER_API_KEY": "test",
            "ASTRA_OMNIROUTE_ORDER": "openrouter",
            "ASTRA_OPENROUTER_MODEL": "openrouter/free",
        }, clear=True):
            with patch("astra_v2.omniroute._openai_compatible", return_value=data) as request:
                with patch("astra_v2.omniroute._validate",
                           side_effect=[ValueError("OpenRouter requires a concrete visual_prompt"),
                                        {"title": "validated"}]):
                    result = omniroute.generate(set(), set())
        self.assertEqual(result, {"title": "validated"})
        self.assertEqual(request.call_count, 2)
        correction = request.call_args_list[1].kwargs["retry_guidance"]
        self.assertIn("Every beat MUST include", correction)
        self.assertIn("visual_prompt", correction)
        self.assertIn("one simple visible action", correction)
        self.assertIn("Environment tag: <story_environment>", correction)
        self.assertIn("Never omit visual_prompt", correction)
        self.assertIn("Never use human actors", correction)

    def test_openrouter_empty_response_logs_shape_without_content(self):
        import json
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({"choices": [{"message": {"content": None}, "finish_reason": "length"}]}).encode()
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test"}, clear=True):
            with patch("astra_v2.omniroute.urllib.request.urlopen", return_value=Response()):
                with self.assertRaisesRegex(ValueError, "finish_reason=length"):
                    omniroute._openai_compatible(
                        "OpenRouter", "https://example.invalid/chat/completions",
                        "openrouter/free", "OPENROUTER_API_KEY", set())

    def test_openrouter_paid_model_rejected(self):
        with patch.dict(os.environ, {
            "ASTRA_OPENROUTER_ENABLED": "1", "OPENROUTER_API_KEY": "test",
            "ASTRA_OMNIROUTE_ORDER": "openrouter",
            "ASTRA_OPENROUTER_MODEL": "some/model"}, clear=True):
            with self.assertRaises(RuntimeError):
                omniroute.generate(set(), set())

    def test_groq_not_called_without_secret(self):
        with patch.dict(os.environ, {"ASTRA_GROQ_ENABLED": "1"}, clear=True):
            self.assertFalse(omniroute.enabled())

    def test_groq_not_called_without_explicit_free_plan_confirmation(self):
        with patch.dict(os.environ, {
            "ASTRA_GROQ_ENABLED": "1", "GROQ_API_KEY": "test",
        }, clear=True):
            self.assertFalse(omniroute.enabled())

    def test_groq_missing_visual_prompt_gets_bounded_correction_attempt(self):
        data = {"title": "A Quiet Forest", "beats": []}
        with patch.dict(os.environ, {
            "ASTRA_GROQ_ENABLED": "1", "GROQ_API_KEY": "test",
            "ASTRA_GROQ_FREE_CONFIRMED": "1",
            "ASTRA_OMNIROUTE_ORDER": "groq",
        }, clear=True):
            with patch("astra_v2.omniroute._openai_compatible", return_value=data) as request:
                with patch("astra_v2.omniroute._validate", side_effect=[
                    ValueError("Groq requires a concrete visual_prompt"),
                    {"title": "validated"},
                ]):
                    result = omniroute.generate(set(), set())
        self.assertEqual(result, {"title": "validated"})
        self.assertEqual(request.call_count, 2)
        correction = request.call_args_list[1].kwargs["retry_guidance"]
        self.assertIn("Every beat MUST include", correction)
        self.assertIn("visual_prompt", correction)
        self.assertIn("one concrete, simple visible action", correction)
        self.assertIn("Environment tag: <story_environment>", correction)
        self.assertIn("never omit visual_prompt", correction)

    def test_groq_enabled_only_after_free_plan_confirmation(self):
        with patch.dict(os.environ, {
            "ASTRA_GROQ_ENABLED": "1", "GROQ_API_KEY": "test",
            "ASTRA_GROQ_FREE_CONFIRMED": "1",
        }, clear=True):
            self.assertTrue(omniroute.enabled())

    def test_gemini_not_called_without_explicit_free_plan_confirmation(self):
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_ENABLED": "1", "GEMINI_API_KEY": "test",
        }, clear=True):
            self.assertFalse(omniroute.enabled())
            with patch("astra_v2.omniroute_gemini.generate") as gemini:
                self.assertIsNone(omniroute.generate(set(), set()))
                gemini.assert_not_called()

    def test_gemini_enabled_only_after_explicit_free_plan_confirmation(self):
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_ENABLED": "1", "GEMINI_API_KEY": "test",
            "ASTRA_GEMINI_FREE_CONFIRMED": "1",
        }, clear=True):
            self.assertTrue(omniroute.enabled())

    def test_preload_workflow_defaults_gemini_to_free_confirmation_off(self):
        from pathlib import Path
        workflow = Path(".github/workflows/astra-v2-preload.yml").read_text()
        self.assertIn("vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", workflow)
        self.assertIn("ASTRA_GEMINI_FREE_CONFIRMED: ${{ vars.ASTRA_GEMINI_FREE_CONFIRMED || '0' }}", workflow)
        publisher = Path(".github/workflows/astra-v2-publish.yml").read_text()
        self.assertIn("vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", publisher)
        self.assertIn("ASTRA_GEMINI_FREE_CONFIRMED: ${{ vars.ASTRA_GEMINI_FREE_CONFIRMED || '0' }}", publisher)


if __name__ == "__main__":
    unittest.main()
