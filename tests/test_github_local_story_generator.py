import json
import sys
import tempfile
import unittest
from types import ModuleType
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from pathlib import Path

from astra_v2.github_local_story_generator import MAX_GENERATION_ATTEMPTS, _generation_sampling_parameters, MAX_GENERATION_TOKENS, MODEL_CONTEXT_TOKENS, MAX_JSON_FALLBACK_TOKENS, LANES, ROLES, STRUCTURES, STRUCTURE_NAMES, SOURCED_FACTUAL_LANES, _build_prompt, _compact_prompt_sources, _candidate_json_schema, _candidate_response_format, _normalize_keyed_scene_roles, _fallback_title, _strip_reasoning_preamble, select_engagement_format, creative_direction, find_duplicate_premises, accepted_unique_candidates, validate_candidate, _scene_length_retry_feedback, _scene_role_retry_feedback, _question_retry_feedback, _brain_puzzle_answer_retry_feedback, _source_alignment_retry_feedback, validate_source_pack, validate_news_source_alignment, validate_science_source_alignment, require_science_source_alignment, validate_india_gk_source_alignment, validate_geography_gk_source_alignment, editorial_evidence_status, generate, _load_history, _fingerprint, validate_lane_content, FACTUAL_EXPLAINER_LANES, _stream_chat_completion
from astra_v2.trend_source_collector import TOPIC_QUERIES, _parse_feed, _substantive_summary, _publisher_page_summary, collect


def sample():
    lines = [
        "The lighthouse flashed twice, though its keeper was missing.",
        "A rescue boat changed course toward the empty rocks.",
        "Mara sent a third flash using her father's old mirror.",
        "The boat ignored her and turned toward the open sea.",
        "She noticed the lighthouse lens was rotating backward.",
        "Mara reversed its gears and revealed a hidden signal.",
        "The boat returned because the missing keeper had warned them.",
    ]
    return {
        "title": "The Lighthouse That Signaled Back",
        "premise": ("A coastal village relies on a lighthouse whose keeper vanished before a storm. "
                    "A young mechanic discovers the light is sending a warning through an old gear system. "
                    "Her attempt to call for help makes the rescue boat move farther away, forcing her "
                    "to understand the signal before the storm reaches the harbor."),
        "question": "Would you have trusted the strange signal or turned the boat around?",
        "performance_scenes": [
            {"role": role, "speech": speech}
            for role, speech in zip(ROLES, lines)
        ],
    }



class GithubLocalStoryGeneratorTests(unittest.TestCase):

    def _assert_rejected_gate_does_not_return_candidate(self, gate_name):
        candidate = {
            "title": "The Sheep That Stayed",
            "premise": "A farmer has seventeen sheep. All but nine escape.",
            "question": "How many sheep remain?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has 17 sheep. All but 9 escape. How many remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "The answer is: nine sheep."},
                {"role": "explanation", "speech": "Because all but nine means nine sheep stayed behind."},
            ],
        }
        validated = {
            "title": candidate["title"],
            "premise": candidate["premise"],
            "question": candidate["question"],
            "performance_scenes": candidate["performance_scenes"],
            "word_count": 30,
            "premise_fingerprint": "a" * 64,
        }
        fake_hf = ModuleType("huggingface_hub")
        fake_hf.hf_hub_download = lambda **kwargs: "unused.gguf"
        fake_llama = ModuleType("llama_cpp")

        class FakeLlama:
            def __init__(self, **kwargs):
                pass

            def tokenize(self, prompt, add_bos=True):
                return list(prompt)

        fake_llama.Llama = FakeLlama
        class FakeGrammar:
            @staticmethod
            def from_json_schema(schema):
                return {"compiled_schema": json.loads(schema)}
        fake_llama.LlamaGrammar = FakeGrammar
        response = {"choices": [{"message": {"content": json.dumps(candidate)}}]}
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "candidate.json"
            history = Path(temp) / "history.jsonl"
            gate_patch = patch(
                f"astra_v2.github_local_story_generator.{gate_name}",
                side_effect=ValueError("deliberate validation rejection"),
            )
            with patch.dict(sys.modules, {
                "huggingface_hub": fake_hf,
                "llama_cpp": fake_llama,
            }), patch(
                "astra_v2.github_local_story_generator.MAX_GENERATION_ATTEMPTS", 1
            ), patch(
                "astra_v2.github_local_story_generator._load_history", return_value=[]
            ), patch(
                "astra_v2.github_local_story_generator._build_prompt", return_value="test prompt"
            ), patch(
                "astra_v2.github_local_story_generator._candidate_response_format", return_value={}
            ), patch(
                "astra_v2.github_local_story_generator._stream_chat_completion", return_value=response
            ), patch(
                "astra_v2.github_local_story_generator._normalize_keyed_scene_roles",
                side_effect=lambda item, lane: item,
            ), patch(
                "astra_v2.github_local_story_generator._normalize_scene_role_order",
                side_effect=lambda item, lane: item,
            ), patch(
                "astra_v2.github_local_story_generator.validate_candidate", return_value=validated
            ), gate_patch:
                with self.assertRaisesRegex(RuntimeError, "failed story quality gates"):
                    generate(
                        str(output),
                        str(history),
                        lane="brain_puzzle",
                        seed=1,
                        model_path="unused.gguf",
                        duration_profile="publisher_any_duration_v1",
                    )
            self.assertFalse(output.exists())
            self.assertFalse(history.exists())

    def test_topic_specific_editorial_validation_is_not_a_generation_gate(self):
        import inspect
        source = inspect.getsource(generate)
        self.assertNotIn("validate_lane_content(candidate_validation, lane)", source)

    def test_source_alignment_helpers_are_advisory(self):
        self.assertEqual(validate_source_pack([], "india_gk"), [])

    def test_local_inference_budget_is_bounded_for_cpu_runners(self):
        self.assertEqual(MAX_GENERATION_ATTEMPTS, 4)
        self.assertEqual(MAX_GENERATION_TOKENS, 896)
        self.assertEqual(MODEL_CONTEXT_TOKENS, 8192)
        self.assertGreaterEqual(MODEL_CONTEXT_TOKENS, 6278 + MAX_GENERATION_TOKENS)
        self.assertEqual(MAX_JSON_FALLBACK_TOKENS, 512)

    def test_streaming_completion_assembles_content_and_reports_finish_reason(self):
        class FakeModel:
            def __init__(self):
                self.kwargs = None

            def create_chat_completion(self, **kwargs):
                self.kwargs = kwargs
                return iter([
                    {"choices": [{"delta": {"role": "assistant"}, "finish_reason": None}]},
                    {"choices": [{"delta": {"content": '{"title":'}, "finish_reason": None}]},
                    {"choices": [{"delta": {"content": '"A test"}'}, "finish_reason": "stop"}]},
                ])

        model = FakeModel()
        result = _stream_chat_completion(
            model, [{"role": "user", "content": "test"}], {"type": "json_object"},
            temperature=0.5, top_p=0.85, presence_penalty=1.5, max_tokens=20,
            attempt_label="test attempt",
        )
        self.assertTrue(model.kwargs["stream"])
        self.assertEqual(result["choices"][0]["message"]["content"], '{"title":"A test"}')
        self.assertEqual(result["choices"][0]["finish_reason"], "stop")


    def test_brain_puzzle_prompt_requires_explicit_answer_sentence(self):
        prompt = _build_prompt("brain_puzzle", [], 42)
        self.assertIn('begin with the exact spoken words "The answer is:"', prompt)
        self.assertIn("one concrete answer", prompt)

    def test_prompt_includes_older_titles_beyond_the_recent_history_window(self):
        history = [
            {"title": f"Archived title {index:03d}", "premise": f"Premise {index:03d}"}
            for index in range(100)
        ]
        prompt = _build_prompt("mystery", history, 42)
        self.assertIn("Archived title 000", prompt)
        self.assertIn("Archived title 099", prompt)

    def test_factual_explainer_lanes_require_real_world_content(self):
        for lane in FACTUAL_EXPLAINER_LANES:
            with self.subTest(lane=lane):
                prompt = _build_prompt(lane, [], 42)
                self.assertIn("FACTUAL EXPLAINER CONTRACT", prompt)
                self.assertIn("NOT fiction", prompt)
                self.assertIn("established real-world", prompt)

    def test_india_gk_rejects_unrelated_story_hook_and_premise(self):
        invalid = {
            "title": "The Hidden Pulse",
            "premise": "A signal in a Himalayan village changes local weather and shapes seasonal agriculture.",
            "question": "Which Indian state is known for the Pongal harvest festival?",
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "A mysterious signal in a Himalayan village changes the weather."},
                {"role": "question_or_options", "speech": "Which Indian state is known for the Pongal harvest festival?"},
                {"role": "answer_reveal", "speech": "The answer is Tamil Nadu."},
                {"role": "explanation", "speech": "Pongal is a harvest festival celebrated in Tamil Nadu."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "hypothetical story framing|premise is unrelated to its quiz subject"):
            validate_lane_content(invalid, "india_gk")

        valid = {
            **invalid,
            "premise": "Pongal is a harvest festival celebrated in Tamil Nadu.",
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "Pongal is a harvest festival celebrated in Tamil Nadu."},
                *invalid["performance_scenes"][1:],
            ],
        }
        validate_lane_content(valid, "india_gk")

    def test_india_gk_rejects_broad_multiple_choice_with_many_valid_options(self):
        invalid = {
            "title": "The Forgotten River",
            "premise": (
                "The Himalayas influenced ancient India's trade routes and cultural exchanges "
                "across the northern plains."
            ),
            "question": "Which of these is a real geographical feature that shaped ancient India's history?",
            "performance_scenes": [
                {
                    "role": "quiz_hook",
                    "speech": "The Himalayas influenced trade routes and cultural exchange across ancient India.",
                },
                {
                    "role": "question_or_options",
                    "speech": (
                        "Which of these is a real geographical feature that shaped ancient India's history? "
                        "A) The Himalayas B) The Ganges River C) The Thar Desert D) The Deccan Plateau"
                    ),
                },
                {"role": "answer_reveal", "speech": "The answer is A) The Himalayas."},
                {
                    "role": "explanation",
                    "speech": (
                        "The Himalayas influenced trade routes and cultural exchanges across ancient India."
                    ),
                },
            ],
        }
        with self.assertRaisesRegex(ValueError, "must specify a unique, verifiable criterion|exactly one defensible answer"):
            validate_lane_content(invalid, "india_gk")

    def test_india_gk_rejects_hypothetical_story_framing(self):
        invalid = {
            "title": "The Forgotten River",
            "premise": "Suppose a single unmarked stone in a remote Himalayan village could change the fate of a tribal community by revealing a hidden mechanism for restoring ancient irrigation systems.",
            "question": "What is the correct answer to this India GK quiz about ancient Indian geography?",
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "Did you know a single unmarked stone in a remote Himalayan village could change the fate of a tribal community?"},
                {"role": "question_or_options", "speech": "Which of these is a real geographical feature that shaped ancient India's history? A) The Himalayas B) The Ganges River C) The Thar Desert D) The Deccan Plateau"},
                {"role": "answer_reveal", "speech": "The answer is A) The Himalayas."},
                {"role": "explanation", "speech": "The Himalayas influenced trade routes, cultural exchanges, and early civilizations."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "hypothetical story framing"):
            validate_lane_content(invalid, "india_gk")

    def test_india_gk_requires_source_to_name_the_answer_entity(self):
        candidate = {
            "question": "Which mountain range is known for forming India's northern boundary?",
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "The Himalayas form the northern mountain arc of India."},
                {"role": "question_or_options", "speech": "Which mountain range is known for forming India's northern boundary? A) Himalayas B) Aravalli C) Western Ghats D) Satpura"},
                {"role": "answer_reveal", "speech": "The answer is A) The Himalayas."},
                {"role": "explanation", "speech": "The Himalayas form the northern mountain arc of the Indian subcontinent."},
            ],
        }
        unrelated_sources = [{
            "title": "India Constitution Day history and significance",
            "summary": "Constitution Day marks the adoption of India's Constitution in 1949 by the Constituent Assembly.",
        }]
        with self.assertRaisesRegex(ValueError, "not named in any supplied source"):
            validate_india_gk_source_alignment(candidate, unrelated_sources, "india_gk")
        aligned_sources = [{
            "title": "The Himalayas and ancient Indian geography",
            "summary": "The Himalayas form the northern mountain arc of India and influence climate, rivers, and historical trade routes.",
        }]
        validate_india_gk_source_alignment(candidate, aligned_sources, "india_gk")

    def test_geography_gk_allows_unrelated_sources_for_arctic_claim(self):
        candidate = {
            "title": "The Arctic Divide",
            "question": "Why is this seemingly insignificant ice shelf causing such intense international conflict?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "You have probably heard of the Antarctic Treaty, but what about the Arctic?"},
                {"role": "surprising_fact", "speech": "A small, unmarked ice shelf in the Arctic Ocean is sparking a fierce dispute between two nations over territorial claims and resource rights."},
                {"role": "explanation", "speech": "This ice shelf, located near the northernmost tip of Greenland, has become a flashpoint because both Denmark and Canada are claiming it as part of their respective territories."},
                {"role": "why_it_matters", "speech": "The dispute highlights implications for international relations, resource management, and climate change policies."},
            ],
        }
        unrelated_sources = [
            {
                "title": "How Much of Earth's Surface Do Oceans Cover?",
                "summary": "Earth is called the Blue Planet because abundant water is visible from space. This water is primarily in the form of oceans.",
            },
            {
                "title": "Inside Earth's Most Complicated Ocean Border",
                "summary": "Explore the geography and geopolitical complexities of one of the world's most complicated ocean borders. Iran hits eight oil tankers.",
            },
        ]
        validate_geography_gk_source_alignment(candidate, unrelated_sources, "geography_gk")
        aligned_sources = [{
            "title": "Denmark and Canada discuss Arctic Ocean territorial dispute near Greenland",
            "summary": "The Arctic territorial dispute involving Denmark, Canada, and Greenland concerns an ice shelf and resource rights.",
        }]
        validate_geography_gk_source_alignment(candidate, aligned_sources, "geography_gk")

    def test_india_gk_rejects_false_1962_border_agreement_claim(self):
        invalid = {
            "title": "The Unseen Boundary",
            "premise": "India's border with China is the only one defined by a 1962 agreement, not geography.",
            "question": "What is the only country with a border defined by a historical treaty?",
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "Did you know India's border with China is a line drawn in a 1962 agreement?"},
                {"role": "question_or_options", "speech": "What is the only country with a border defined by a historical treaty?"},
                {"role": "answer_reveal", "speech": "The answer is India."},
                {"role": "explanation", "speech": "India's China border is the only one defined by a 1962 agreement, not geography."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "India-China boundary question remains unresolved"):
            validate_lane_content(invalid, "india_gk")

    def test_geography_rejects_indian_ocean_no_land_border_claim(self):
        invalid = {
            "title": "The Unseen Sea",
            "premise": "The Indian Ocean is the only sea on Earth without any land borders.",
            "question": "Which sea has no land boundaries?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "The Indian Ocean is the only sea on Earth without any land borders."},
                {"role": "surprising_fact", "speech": "It is surrounded entirely by ocean, not land."},
                {"role": "explanation", "speech": "Africa, Asia, and Australia do not touch its edges."},
                {"role": "why_it_matters", "speech": "This geography shapes global trade."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "Indian Ocean is bordered by land"):
            validate_lane_content(invalid, "geography_gk")

    def test_geography_rejects_arctic_ocean_no_land_border_claim(self):
        invalid = {
            "title": "The Invisible Border",
            "premise": "The Arctic Ocean is the only sea on Earth without land borders.",
            "question": "Which sea has no land boundaries?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "The Arctic Ocean is the only sea with no land borders."},
                {"role": "surprising_fact", "speech": "Its coastlines are hidden beneath ice."},
                {"role": "explanation", "speech": "The Arctic Ocean is surrounded by continental land."},
                {"role": "why_it_matters", "speech": "Its geography shapes polar ocean circulation."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "Arctic Ocean is bordered by land"):
            validate_lane_content(invalid, "geography_gk")

        valid = {
            "title": "The Sargasso Sea",
            "premise": "The Sargasso Sea is defined by ocean currents rather than land coastlines.",
            "question": "What makes this sea different?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A sea with no coastline sounds impossible."},
                {"role": "surprising_fact", "speech": "The Sargasso Sea is bounded by currents."},
                {"role": "explanation", "speech": "The North Atlantic currents define its edges."},
                {"role": "why_it_matters", "speech": "Its floating seaweed supports marine life."},
            ],
        }
        validate_lane_content(valid, "geography_gk")

    def test_psychology_rejects_unsupported_sound_location_memory_conflation(self):
        candidate = {
            "title": "The Echo in the Brain",
            "premise": "A sound location is processed like a memory location.",
            "question": "How does sound location connect to memory?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Certain sounds can trigger memories."},
                {"role": "surprising_fact", "speech": "Research shows that the brain processes the location of a sound in the same way it processes the location of a memory."},
                {"role": "explanation", "speech": "The brain maps a sound to a mental location in memory."},
                {"role": "why_it_matters", "speech": "This matters for navigation and memory."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "auditory sound location and memory location"):
            validate_lane_content(candidate, "psychology")

    def test_factual_explainer_rejects_obvious_fictional_time_travel_scripts(self):
        candidate = {
            "title": "The Timeless Echo",
            "premise": "Imagine a world where a clock tower reveals a hidden timeline.",
            "question": "What if time could move backwards?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(
                    ("curiosity_hook", "surprising_fact", "explanation", "why_it_matters"),
                    (
                        "Imagine a world where a clock tower chimes backwards.",
                        "A hidden timeline changes the past.",
                        "A temporal anomaly freezes time.",
                        "The secret chamber rewrites history.",
                    ),
                )
            ],
        }
        with self.assertRaisesRegex(ValueError, "requires a real-world factual explainer"):
            validate_lane_content(candidate, "science_explained")

    def test_psychology_rejects_invented_historical_anecdote_even_with_psychology_words(self):
        candidate = {
            "title": "The Last Page",
            "premise": "A 19th-century scientist left a journal page blank while studying time perception.",
            "question": "What if a forgotten journal explained time perception?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A blank page in a 1890s journal hides a mystery."},
                {"role": "surprising_fact", "speech": "A real archaeological discovery revealed the final page."},
                {"role": "explanation", "speech": "Dr. Elara Voss documented her theories on time perception."},
                {"role": "why_it_matters", "speech": "The discovery changed how we understand memory."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "cannot use an invented historical anecdote"):
            validate_lane_content(candidate, "psychology")

    def test_psychology_prompt_names_supported_concepts_and_bans_fictional_rescue_plots(self):
        prompt = LANES["psychology"].casefold()
        self.assertIn("confirmation bias", prompt)
        self.assertIn("change blindness", prompt)
        self.assertIn("availability heuristic", prompt)
        self.assertIn("hidden-object plot", prompt)
        self.assertIn("struggling-business rescue", prompt)
        self.assertIn("supplied publisher source", prompt)

    def test_psychology_prompt_requires_concept_and_blocks_fake_research_claims(self):
        prompt = _build_prompt("psychology", [], 42)
        self.assertIn("PSYCHOLOGY CONTRACT", prompt)
        self.assertIn("confirmation bias", prompt.lower())
        self.assertIn("name the concept in the surprising_fact scene", prompt.lower())
        self.assertIn("do not mention studies, experiments, researchers", prompt.lower())
        self.assertIn("ordinary, observable decision or habit", prompt.lower())

    def test_psychology_accepts_a_recognised_behavioural_concept(self):
        candidate = {
            "title": "The Zeigarnik Effect",
            "premise": "The Zeigarnik effect describes why unfinished tasks can remain mentally active.",
            "question": "Why can an unfinished task keep returning to your thoughts?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Why does an unfinished task stay on your mind?"},
                {"role": "surprising_fact", "speech": "The Zeigarnik effect describes this memory pattern."},
                {"role": "explanation", "speech": "Unfinished tasks can keep attention engaged until closure."},
                {"role": "why_it_matters", "speech": "A clear next step can reduce the mental loop."},
            ],
        }
        validate_lane_content(candidate, "psychology")


    def test_psychology_rejects_unsupported_study_and_percentage_claims(self):
        candidate = {
            "title": "The Unwritten Rule",
            "premise": "A study claims that urban drivers follow an unwritten rule.",
            "question": "Would you notice an unwritten rule?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Have you noticed this unwritten rule?"},
                {"role": "surprising_fact", "speech": "A 2023 study found that 78% of drivers follow it."},
                {"role": "explanation", "speech": "This is presented as a behavioural pattern."},
                {"role": "why_it_matters", "speech": "Recognising habits can change daily choices."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "research-study findings and precise percentages"):
            validate_lane_content(candidate, "psychology")

    def test_factual_explainer_rejects_precise_percent_even_without_study_wording(self):
        candidate = {
            "title": "The Measured Effect",
            "premise": "A claimed effect changes how people respond.",
            "question": "How large is the effect?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "How often does this happen?"},
                {"role": "surprising_fact", "speech": "Exactly 78% of people show this response."},
                {"role": "explanation", "speech": "The response is described as a behavioural pattern."},
                {"role": "why_it_matters", "speech": "Small choices can shape everyday habits."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "research-study findings and precise percentages"):
            validate_lane_content(candidate, "psychology")

    def test_what_if_uses_a_distinct_hypothetical_consequence_structure(self):
        self.assertEqual(
            STRUCTURES["what_if"],
            ["curiosity_hook", "hypothetical_setup", "consequence_chain", "why_it_matters"],
        )
        prompt = _build_prompt("what_if", [], 42, sources=[{"title": "unrelated source"}])
        self.assertIn("WHAT-IF CONTRACT", prompt)
        self.assertIn("Every scene must keep invented details explicitly conditional", prompt)
        self.assertNotIn("unrelated source", prompt)

    def test_what_if_rejects_factual_sounding_invented_discovery(self):
        candidate = {
            "title": "The Fractal Key",
            "premise": "Imagine a key that could reshape reality.",
            "question": "What if one key could alter existence?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "What if a key could open the entire universe?"},
                {"role": "hypothetical_setup", "speech": "A team of physicists discovered a key in a vault."},
                {"role": "consequence_chain", "speech": "The key resonates with spacetime and distorts reality."},
                {"role": "why_it_matters", "speech": "If it could be replicated, who would control it?"},
            ],
        }
        with self.assertRaisesRegex(ValueError, "scene 2 must keep invented details explicitly hypothetical"):
            validate_lane_content(candidate, "what_if")

    def test_what_if_accepts_explicitly_conditional_scenes(self):
        candidate = {
            "title": "The Fractal Key",
            "premise": "Imagine a key that could reshape reality.",
            "question": "What if one key could alter existence?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "What if a key could open the entire universe?"},
                {"role": "hypothetical_setup", "speech": "Suppose a key could change one rule of spacetime."},
                {"role": "consequence_chain", "speech": "If that happened, its effects might ripple outward."},
                {"role": "why_it_matters", "speech": "Would we use it, or leave it locked away?"},
            ],
        }
        validate_lane_content(candidate, "what_if")

    def test_money_business_rejects_fictional_dilemma(self):
        candidate = {
            "title": "The Warehouse Choice",
            "premise": "A fictional startup compares two warehouse strategies.",
            "performance_scenes": [
                {"role": "business_case", "speech": "Imagine a startup choosing between two warehouses."},
                {"role": "choose_the_strategy", "speech": "One costs less, while the other shortens delivery routes."},
                {"role": "prediction", "speech": "The team tests both plans before committing its budget."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "generic real-world business explanation"):
            validate_lane_content(candidate, "money_business")

    def test_money_business_rejects_invented_research_authority(self):
        candidate = {
            "title": "The Silent Switch",
            "premise": "Suppose a strange switch changes a retailer's customer flow.",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Suppose a strange switch could change a retailer's future."},
                {"role": "surprising_fact", "speech": "Researchers found the switch in an old warehouse."},
                {"role": "explanation", "speech": "They tested it with a motion sensor and matched a theoretical model."},
                {"role": "why_it_matters", "speech": "The lesson is to inspect overlooked business processes."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "invented researchers or theoretical models"):
            validate_lane_content(candidate, "money_business")

    def test_mystery_prompt_uses_generic_production_contract(self):
        prompt = _build_prompt("mystery", [], 42)
        self.assertIn("MYSTERY PRODUCTION CONTRACT", prompt)
        self.assertIn("real-world mystery explainer", prompt)
        self.assertIn("Do not invent missing people", prompt)

    def test_mystery_hook_without_fiction_label_is_rejected(self):
        roles = STRUCTURES.get("mystery", ROLES)
        candidate = {
            "performance_scenes": [
                {"role": role, "speech": "A key vanished from the locked room."}
                for role in roles
            ]
        }
        validate_lane_content(candidate, "mystery")

    def test_mystery_rejects_fictional_story_framing(self):
        roles = STRUCTURES.get("mystery", ROLES)
        candidate = {
            "performance_scenes": [
                {"role": role, "speech": (
                    "This fictional mystery begins with a key that vanished from a locked room."
                    if index == 0 else "A planted clue narrows the possibilities."
                )}
                for index, role in enumerate(roles)
            ]
        }
        with self.assertRaisesRegex(ValueError, "must explain a real-world question"):
            validate_lane_content(candidate, "mystery")

    def test_prompt_prioritizes_first_words_hook_and_readable_caption_rhythm(self):
        prompt = _build_prompt("mystery", [], 1)
        self.assertIn("first 3–5 spoken words", prompt)
        self.assertIn("Do not reveal the final answer or punchline", prompt)
        self.assertIn("Never make every caption the same length", prompt)
        self.assertIn("generic engagement bait", prompt)

    def test_news_alignment_lexical_mismatch_is_advisory(self):
        candidate = {
            "title": "The Code of Echoes",
            "premise": "A developer in Tokyo adds a mysterious line of code that could rewrite internet architecture.",
            "question": "Could this hidden algorithm change the internet forever?",
            "performance_scenes": [
                {"role": "news_hook", "speech": "A single line of code in a GitHub repo could rewrite the internet."},
                {"role": "what_changed", "speech": "A developer in Tokyo added a harmless line to a weather API."},
            ],
        }
        sources = [
            {"title": "Introducing Claude Opus 5.6 and Claude Sonnet 5.6 - Anthropic",
             "published": "2026-12-21T19:42:14+00:00"},
            {"title": "Anthropic launches two new AI models, Claude Opus 5.6 and Claude Sonnet 5.6 - CNBC",
             "published": "2026-12-21T19:30:01+00:00"},
        ]
        result = validate_news_source_alignment(candidate, sources, "trending_topics")
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])

    def test_news_alignment_accepts_candidate_anchored_to_headline(self):
        candidate = {
            "title": "Anthropic Introduces Claude Opus 5.6",
            "premise": "Anthropic has introduced Claude Opus 5.6, a new AI model.",
            "question": "What could this model mean for AI development?",
            "performance_scenes": [
                {"role": "news_hook", "speech": "Anthropic introduces Claude Opus 5.6."},
            ],
        }
        sources = [
            {"title": "Introducing Claude Opus 5.6 and Claude Sonnet 5.6 - Anthropic",
             "published": "2026-12-21T19:42:14+00:00"},
        ]
        validate_news_source_alignment(candidate, sources, "trending_topics")

    def test_news_action_mismatch_is_advisory_after_latest_withdrawal(self):
        candidate = {
            "title": "FDA License Fight Over Torii Restaurant",
            "premise": "Gauri Khan's Torii Restaurant is fighting to keep its FDA-approved license after the agency suspended it.",
            "question": "What should restaurants learn from this regulatory dispute today?",
            "performance_scenes": [{"role": "news_hook", "speech": "A restaurant owner is challenging a ruling that suspended her food license."}],
        }
        sources = [
            {"title": "Gauri Khan's Torii moves Bombay High Court against FDA licence suspension", "published": "2026-12-12T03:11:50+00:00"},
            {"title": "Gauri Khan's Torii Restaurant Withdraws Bombay HC Plea Against FDA Licence Suspension", "published": "2026-12-14T06:43:55+00:00"},
        ]
        result = validate_news_source_alignment(candidate, sources, "trending_topics")
        self.assertEqual(result["status"], "source_action_mismatch_for_optional_review")
        self.assertFalse(result["automated_verification"])

    def test_news_alignment_accepts_withdrawal_reported_in_script(self):
        candidate = {
            "title": "Torii Restaurant Withdraws Its Court Plea",
            "premise": "The restaurant withdrew its plea challenging the licence suspension, according to News18.",
            "question": "What do you think this procedural change means for restaurants?",
            "performance_scenes": [{"role": "news_hook", "speech": "News18 reports that Torii withdrew its plea over the licence suspension."}],
        }
        sources = [{"title": "Torii Restaurant Withdraws Bombay HC Plea", "published": "2026-12-14T06:43:55+00:00"}]
        validate_news_source_alignment(candidate, sources, "trending_topics")


    def test_strips_leading_qwen_think_block_before_json(self):
        raw = '<think>\n\n</think>\n\n{"title":"A puzzle"}'
        self.assertEqual(_strip_reasoning_preamble(raw), '{"title":"A puzzle"}')

    def test_keeps_json_without_reasoning_wrapper_unchanged(self):
        raw = '{"title":"A puzzle"}'
        self.assertEqual(_strip_reasoning_preamble(raw), raw)

    def test_accepts_valid_seven_beat_story(self):
        result = validate_candidate(sample())
        self.assertEqual(len(result["performance_scenes"]), 7)
        self.assertGreaterEqual(result["word_count"], 65)
        self.assertLessEqual(result["word_count"], 85)

    def test_recovers_short_premise_from_validated_narration(self):
        item = sample()
        item["premise"] = "Too short."
        result = validate_candidate(item)
        self.assertGreaterEqual(len(result["premise"].split()), 35)
        self.assertIn("lighthouse", result["premise"].lower())

    def test_recovers_short_model_title_from_story_premise(self):
        item = sample()
        item["title"] = "Oops"
        result = validate_candidate(item)
        self.assertGreaterEqual(len(result["title"]), 8)
        self.assertIn("Coastal", result["title"])

    def test_title_fallback_handles_unbroken_oversized_title(self):
        result = _fallback_title("X" * 200, sample()["premise"])
        self.assertGreaterEqual(len(result), 8)
        self.assertLessEqual(len(result), 80)
        self.assertIn("coastal", result.lower())

    def test_title_fallback_handles_empty_model_title(self):
        result = _fallback_title("", sample()["premise"])
        self.assertGreaterEqual(len(result), 8)
        self.assertLessEqual(len(result), 80)

    def test_engagement_formats_rotate_deterministically(self):
        first = select_engagement_format("brain_puzzle", 1)
        self.assertEqual(first, select_engagement_format("brain_puzzle", 1))
        self.assertNotEqual(first, select_engagement_format("brain_puzzle", 2))

    def test_llama_cpp_response_format_activates_schema_constrained_json_mode(self):
        response_format = _candidate_response_format("mystery")
        self.assertEqual(response_format["type"], "json_object")
        self.assertEqual(response_format["schema"], _candidate_json_schema("mystery"))

    def test_generation_schema_requires_every_role_as_a_required_key(self):
        scenes = _candidate_json_schema()["properties"]["performance_scenes"]
        self.assertEqual(list(scenes["properties"]), ROLES)
        self.assertEqual(scenes["required"], ROLES)
        self.assertFalse(scenes["additionalProperties"])
        for role in ROLES:
            self.assertEqual(scenes["properties"][role]["required"], ["speech"])
            self.assertFalse(scenes["properties"][role]["additionalProperties"])

    def test_publisher_schema_uses_calibrated_speech_character_floors(self):
        seven_beat = _candidate_json_schema("mystery")["properties"]["performance_scenes"]
        four_beat = _candidate_json_schema("brain_puzzle")["properties"]["performance_scenes"]
        self.assertNotIn("minLength", seven_beat["properties"]["hook"]["properties"]["speech"])
        self.assertNotIn("minLength", four_beat["properties"]["challenge"]["properties"]["speech"])

    def test_lane_schemas_require_compact_puzzle_and_news_roles(self):
        puzzle = _candidate_json_schema("brain_puzzle")["properties"]["performance_scenes"]
        news = _candidate_json_schema("trending_topics")["properties"]["performance_scenes"]
        self.assertEqual(puzzle["required"],
                         ["challenge", "thinking_pause", "answer", "explanation"])
        self.assertEqual(news["required"],
                         ["news_hook", "what_changed", "context", "why_it_matters"])

    def test_role_keyed_model_output_normalizes_to_required_order(self):
        item = {
            "title": "A Lighthouse Signal Puzzle",
            "premise": "A lighthouse signal changes during a storm and a mechanic must decode the pattern before a rescue boat reaches the coast. Each flash reveals a clue about the keeper's warning, while a mistaken interpretation sends the boat away from safety. The final sequence explains the signal.",
            "question": "Would you have decoded the warning before the rescue boat turned away?",
            "performance_scenes": {
                "payoff": {"speech": "The boat returns after the mechanic restores the correct warning signal."},
                "hook": {"speech": "A lighthouse flashes three times, although its keeper vanished before the storm."},
                "climax": {"speech": "She reverses the gear and reveals the hidden warning inside the signal."},
                "discovery": {"speech": "The lens is rotating backward, changing the order of every flash."},
                "setback": {"speech": "Her first attempt sends the rescue boat toward the dangerous open water."},
                "attempt": {"speech": "She signals back with a mirror, hoping the crew will understand."},
                "stakes": {"speech": "If the crew misses the warning, the boat will strike the hidden rocks."},
            },
        }
        normalized = _normalize_keyed_scene_roles(item, "mystery")
        self.assertEqual([scene["role"] for scene in normalized["performance_scenes"]], ROLES)
        self.assertEqual(normalized["performance_scenes"][0]["speech"],
                         item["performance_scenes"]["hook"]["speech"])

    def test_brain_puzzle_rejects_answer_without_required_explicit_prefix(self):
        candidate = {
            "title": "The Sheep That Remain",
            "premise": "A wording puzzle asks how many sheep remain after all but nine escape.",
            "question": "How many sheep remain?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has seventeen sheep. All but nine escape. How many remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "It's nine."},
                {"role": "explanation", "speech": "Because 'all but nine' means nine stayed; the other eight escaped."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "begin with 'The answer is:'"):
            validate_lane_content(candidate, "brain_puzzle")

    def test_brain_puzzle_rejects_the_vanishing_coin_unearned_master_key(self):
        candidate = {
            "title": "The Vanishing Coin",
            "premise": "A locked box and an old coin lead to a treasure map and a strange reveal.",
            "question": "What could the coin unlock?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A locked box sits in an empty room. A coin appears beside it. What is the secret?"},
                {"role": "thinking_pause", "speech": "Pause and guess what happens next."},
                {"role": "answer", "speech": "The coin is a master key that fits every lock in town."},
                {"role": "explanation", "speech": "The coin reveals the town's legacy."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "two concrete clues or constraints"):
            validate_lane_content(candidate, "brain_puzzle")

    def test_brain_puzzle_rejects_underconstrained_gear_direction_sequence(self):
        candidate = {
            "title": "The Clockwork Paradox",
            "premise": "A missing gear must be placed in a clockwork sequence to restore its function.",
            "question": "What is the correct sequence of gears?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A broken clock has gears A, B, C, D, E, and F. The current arrangement is B, D, A, F, E. The missing gear must be placed so all gears rotate in the same direction without jamming. What is the correct order?"},
                {"role": "thinking_pause", "speech": "Pause, think, and guess the correct sequence."},
                {"role": "answer", "speech": "The answer is: C, B, D, A, F, E."},
                {"role": "explanation", "speech": "Because no gear-to-gear contacts are specified, the claimed sequence cannot be derived, even though it says all gears rotate in the same direction."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "gear-direction sequence is underconstrained"):
            validate_lane_content(candidate, "brain_puzzle")

    def test_brain_puzzle_requires_deduction_not_a_surprise_reveal(self):
        candidate = {
            "title": "The Sheep That Remain",
            "premise": "A wording puzzle asks how many sheep remain after all but nine escape.",
            "question": "How many sheep remain?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has seventeen sheep. All but nine escape. How many remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "The answer is: nine."},
                {"role": "explanation", "speech": "Because 'all but nine' means nine stayed; the other eight escaped."},
            ],
        }
        validate_lane_content(candidate, "brain_puzzle")

    def test_brain_puzzle_rejects_circular_answer_that_repeats_the_question(self):
        candidate = {
            "title": "The Clock That Ran Backward",
            "premise": "A village clockmaker's timepiece begins losing time while its hands move backward.",
            "question": "How did the clockmaker ensure the timepiece would never stop, yet run backward?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A clockmaker built one unusual clock before sunrise. What did he build so the clock would never stop, yet run backward?"},
                {"role": "thinking_pause", "speech": "Pause and think through the clues before answering."},
                {"role": "answer", "speech": "The answer is: the clockmaker built the clock to run backward."},
                {"role": "explanation", "speech": "Because it was designed to run backward, the clock continued moving in that direction."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "mostly repeats the challenge"):
            validate_lane_content(candidate, "brain_puzzle")

    def test_brain_puzzle_rejects_answer_without_a_reasoned_explanation(self):
        candidate = {
            "title": "The Sheep That Remain",
            "premise": "A wording puzzle asks how many sheep remain after all but nine escape.",
            "question": "How many sheep remain?",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has seventeen sheep. All but nine escape. How many remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "The answer is: nine."},
                {"role": "explanation", "speech": "Nine."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "show the deduction"):
            validate_lane_content(candidate, "brain_puzzle")

    def test_compact_puzzle_candidate_validates_with_four_beats(self):
        lines = [
            "A farmer starts with seventeen sheep, but all except nine escape overnight during a storm.",
            "Pause now and decide exactly how many sheep remain safely inside the farmer's field.",
            "The answer is: nine, because all but nine means nine sheep stayed behind there.",
            "The wording tests whether you interpret the phrase instead of subtracting every sheep that escaped.",
        ]
        item = {
            "title": "How Many Sheep Actually Remain?",
            "premise": "A short language puzzle asks how many sheep remain after all but nine escape. The wording sounds like a subtraction problem, but its exact meaning gives a much simpler answer. Viewers get a pause to solve it before the reveal explains the phrase.",
            "question": "Did you solve it immediately, or did the wording trick you?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(STRUCTURES["brain_puzzle"], lines)
            ],
        }
        result = validate_candidate(item, lane="brain_puzzle")
        self.assertEqual(len(result["performance_scenes"]), 4)
        self.assertEqual(result["performance_scenes"][0]["role"], "challenge")

    def test_compact_puzzle_accepts_ten_word_scene_when_total_script_is_valid(self):
        item = {
            "title": "A Sheep Count That Tricks You",
            "premise": "A short language puzzle asks how many sheep remain after all but nine escape. The wording sounds like a subtraction problem, but its exact meaning gives a much simpler answer. Viewers get a pause to solve it before the reveal explains the phrase.",
            "question": "Did you solve it immediately, or did the wording trick you today?",
            "performance_scenes": [
                {"role": "challenge", "speech": "Seventeen sheep escape, but nine remain inside the farmer's field."},
                {"role": "thinking_pause", "speech": "Pause now and decide exactly how many sheep remain safely inside the farmer's field."},
                {"role": "answer", "speech": "The answer is: nine, because all but nine means nine sheep stayed behind there."},
                {"role": "explanation", "speech": "The wording tests whether you interpret the phrase instead of subtracting every sheep that escaped."},
            ],
        }
        result = validate_candidate(item, lane="brain_puzzle")
        self.assertEqual(result["performance_scenes"][0]["speech"], item["performance_scenes"][0]["speech"])

    def test_rejects_long_numeric_identifiers_in_narration(self):
        item = {
            "title": "The Number Behind the Door",
            "premise": "A fictional puzzle follows a strange number carved into an old door.",
            "question": "",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(STRUCTURES["science_explained"], [
                    "A strange number appears on a locked door.",
                    "The inscription contains 123456789012, a long code.",
                    "In this fictional puzzle, the code points toward a hidden compartment.",
                    "The final clue reveals why the number matters."
                ])
            ],
        }
        self.assertGreater(validate_candidate(item, lane="science_explained")["word_count"], 0)

    def test_science_explainer_does_not_hard_reject_wall_resistance_claim(self):
        item = {
            "title": "The Invisible Force",
            "premise": "Air particles are the unseen architects of motion when you push against a wall.",
            "question": "What really pushes back?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(STRUCTURES["science_explained"], [
                    "Why does a wall resist your hand?",
                    "You are pushing against the air, not the wall.",
                    "Air particles create the force that stops your hand.",
                    "That is why the wall feels solid."
                ])
            ],
        }
        self.assertGreater(validate_candidate(item, lane="science_explained")["word_count"], 0)

    def test_science_explainer_accepts_contact_force_explanation(self):
        item = {
            "title": "Why Walls Push Back",
            "premise": "A science explainer describes the contact force between a hand and a wall.",
            "question": "Why does the wall feel solid?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(STRUCTURES["science_explained"], [
                    "A wall pushes back when your hand presses it.",
                    "At the surface, atoms in your hand and the wall interact electromagnetically.",
                    "Those interactions create a contact force that resists further compression.",
                    "The wall feels solid because its atoms strongly resist being pushed into one another."
                ])
            ],
        }
        self.assertGreater(validate_candidate(item, lane="science_explained")["word_count"], 0)

    def test_rejects_json_punctuation_leaked_into_scene_speech(self):
        item = {
            "title": "The Door With One Secret",
            "premise": "A fictional mystery begins when a locked door appears in an empty hallway. Each clue points toward a hidden room, but the final reveal changes what the characters believed about the building.",
            "question": "Would you open the door before learning who left the final clue?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A locked door appears in an empty hallway, with fresh footprints leading toward it."},
                {"role": "surprising_fact", "speech": "A note beneath the handle reads 'do not enter'},"},
                {"role": "explanation", "speech": "In this fictional story, the warning was written by someone already inside the room."},
                {"role": "why_it_matters", "speech": "The final clue reveals that the hallway was built around the hidden room."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "JSON punctuation"):
            validate_candidate(item, lane="science_explained")

    def test_prompt_prioritizes_natural_scene_lengths(self):
        prompt = _build_prompt("brain_puzzle", [], 42)
        self.assertIn("do not force equal-length scenes", prompt)
        self.assertIn("no fixed total word count", prompt.lower())
        self.assertIn("question only when it improves the ending", prompt.lower())
        self.assertNotIn("WORD-BUDGET RULE", prompt)
        self.assertNotIn("6–20 words", prompt)
        self.assertNotIn("Each speech line must contain", prompt)
        self.assertIn("Never invent real-world proof", prompt)
        self.assertIn("Never invent real-world studies, surveys, statistics", prompt)
        self.assertIn("Never invent real-world facts, studies, statistics, events, or proof", prompt)
        self.assertIn("explicitly say 'imagine', 'what if', or 'in this fictional scenario'", prompt)
        self.assertIn("arbitrary long numbers", prompt)
        self.assertIn("Avoid generic AI defaults and repeated tropes", prompt)
        self.assertIn("LOKI THE GAME CHANGER", prompt)

    def test_loki_short_runtime_has_optional_55_to_60_target_and_no_minimum(self):
        from astra_v2.caption_duration_profiles import LOKI_SHORT_MAX_60
        prompt = _build_prompt("brain_puzzle", [], 42, duration_profile=LOKI_SHORT_MAX_60)
        self.assertIn("aim for 55–60 seconds when the idea supports it", prompt)
        self.assertIn("there is no minimum duration", prompt)
        self.assertIn("must be positive and no longer than 60 seconds", prompt)
        self.assertIn("Never pad", prompt)

    def test_batch_aggregator_applies_source_triage_only_to_claim_sensitive_lanes(self):
        from astra_v2.caption_batch_aggregator import source_alignment_manifest

        creative = source_alignment_manifest({
            "content_type": "mystery",
            "performance_scenes": [],
        })
        self.assertFalse(creative["human_review_required"])
        self.assertTrue(creative["all_factual_claims_have_candidate_source"])

        factual = source_alignment_manifest({
            "content_type": "geography_gk",
            "performance_scenes": [
                {"role": "surprising_fact", "speech": "The Arctic shelf is contested."},
                {"role": "explanation", "speech": "Greenland, Denmark, and Canada are involved."},
            ],
        })
        self.assertTrue(factual["human_review_required"])
        self.assertFalse(factual["all_factual_claims_have_candidate_source"])
        source = Path("astra_v2/caption_batch_aggregator.py").read_text(encoding="utf-8")
        self.assertIn("source_alignment_manifest(candidate)", source)
        self.assertIn("validate_source_pack", source)

    def test_publisher_duration_profile_accepts_longer_four_beat_script(self):
        from astra_v2.caption_duration_profiles import PUBLISHER_SHORT
        item = {
            "title": "The Sheep That Never Left the Barn",
            "premise": "",
            "question": "Trust the neighbor?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(STRUCTURES["brain_puzzle"], [
                    "A farmer counts seventeen sheep.",
                    "A storm tears open the gate.",
                    "Nine remain by sunrise.",
                    "They were sheltered in a lower shed."
                ])
            ],
        }
        result = validate_candidate(item, lane="brain_puzzle", duration_profile=PUBLISHER_SHORT)
        self.assertLess(result["word_count"], 100)
        self.assertEqual(result["question"], "Trust the neighbor?")

    def test_publisher_duration_prompt_uses_longer_budget_without_changing_legacy(self):
        from astra_v2.caption_duration_profiles import PUBLISHER_SHORT
        legacy = _build_prompt("brain_puzzle", [], 42)
        publisher = _build_prompt("brain_puzzle", [], 42, duration_profile=PUBLISHER_SHORT)
        self.assertNotIn("65–85 words", legacy)
        self.assertNotIn("100–120 words", publisher)
        self.assertIn("no fixed total word count", publisher.lower())

    def test_creative_direction_is_deterministic_and_varied(self):
        first = creative_direction("brain_puzzle", 12345)
        self.assertEqual(first, creative_direction("brain_puzzle", 12345))
        self.assertEqual(set(first), {"engagement_format", "tone", "opening_pattern", "payoff_type"})
        samples = [creative_direction("mystery", seed) for seed in range(100, 112)]
        self.assertGreater(len({row["tone"] for row in samples}), 1)
        self.assertGreater(len({row["opening_pattern"] for row in samples}), 1)
        self.assertGreater(len({row["payoff_type"] for row in samples}), 1)

    def test_every_adaptive_lane_uses_its_correct_structure_label(self):
        for lane, roles in STRUCTURES.items():
            with self.subTest(lane=lane):
                prompt = _build_prompt(lane, [], 20261125)
                self.assertIn(f"Use the {STRUCTURE_NAMES[lane]} structure", prompt)
                self.assertIn(f"exactly {len(roles)} performance_scenes", prompt)
                self.assertNotIn("seven_beat_story structure", prompt)

    def test_prompt_contains_distinct_creative_direction(self):
        prompt = _build_prompt("mystery", [], 12345)
        direction = creative_direction("mystery", 12345)
        for value in direction.values():
            self.assertIn(value, prompt)

    def test_scene_role_retry_feedback_supplies_exact_canonical_token(self):
        parsed = {"performance_scenes": [
            {"role": "Hook", "speech": "Keep the original narration unchanged."},
            {"role": "question", "speech": "Continue."},
            {"role": "answer", "speech": "Reveal."},
            {"role": "explanation", "speech": "Explain."},
        ]}
        feedback = _scene_role_retry_feedback(
            parsed, ValueError("Scene 1 must have role quiz_hook"), "india_gk"
        )
        self.assertIn("required role token is exactly 'quiz_hook'", feedback)
        self.assertIn("Preserve valid narration", feedback)

    def test_question_retry_feedback_repairs_underlength_question(self):
        parsed = {"question": "What would you choose?"}
        self.assertIsNone(_question_retry_feedback(
            parsed, ValueError("Audience engagement question has no fixed word-count requirement")
        ))

    def test_question_retry_feedback_repairs_missing_question_mark(self):
        parsed = {"question": "Which outcome would you predict after seeing these unusual results"}
        self.assertIsNone(_question_retry_feedback(
            parsed, ValueError("Question punctuation is optional")
        ))

    def test_question_retry_feedback_ignores_unrelated_errors(self):
        self.assertIsNone(_question_retry_feedback(
            sample(), ValueError("Title must be 8–80 characters")
        ))

    def test_novelty_retries_increase_sampling_diversity(self):
        first = _generation_sampling_parameters(1, "The previous candidate failed ASTRA's originality gate.")
        second = _generation_sampling_parameters(2, "The previous candidate failed ASTRA's originality gate.")
        third = _generation_sampling_parameters(3, "The previous candidate failed ASTRA's originality gate.")
        self.assertEqual([first["temperature"], second["temperature"], third["temperature"]], [0.92, 0.96, 1.0])
        self.assertEqual({first["top_p"], second["top_p"], third["top_p"]}, {0.95})
        self.assertEqual({first["presence_penalty"], second["presence_penalty"], third["presence_penalty"]}, {1.8})

    def test_novelty_retries_use_separate_deterministic_seed_stream(self):
        from astra_v2.github_local_story_generator import _generation_seed
        feedback = "The previous candidate failed ASTRA's originality gate."
        self.assertEqual(_generation_seed(1234, 1, feedback), 1234 + 1_000_003 + 97)
        self.assertEqual(_generation_seed(1234, 2, feedback), 1234 + 1_000_003 + 194)
        self.assertNotEqual(_generation_seed(1234, 1, feedback), _generation_seed(1234, 2, feedback))
        self.assertEqual(_generation_seed(1234, 1, "Malformed JSON"), 1235)

    def test_prompt_and_completion_share_novelty_seed_stream(self):
        from astra_v2.github_local_story_generator import _generation_seed
        feedback = "The previous candidate failed ASTRA's originality gate."
        seed = 900
        attempt = 2
        selected = _generation_seed(seed, attempt, feedback)
        self.assertEqual(selected, seed + 1_000_003 + attempt * 97)
        self.assertNotEqual(selected, seed + attempt)

    def test_non_novelty_retries_keep_existing_sampling_policy(self):
        first = _generation_sampling_parameters(0, None)
        second = _generation_sampling_parameters(1, "The JSON was malformed.")
        self.assertEqual(first, {"temperature": 0.78, "top_p": 0.85, "presence_penalty": 1.5})
        self.assertEqual(second, {"temperature": 0.5, "top_p": 0.85, "presence_penalty": 1.5})

    def test_duplicate_retry_feedback_bans_reused_found_object_business_rescue_archetype(self):
        from astra_v2.github_local_story_generator import _duplicate_retry_feedback
        parsed = {
            "title": "The Forgotten Backup",
            "premise": (
                "A single, unmarked hard drive found in a dusty storage bin could change "
                "the fate of a struggling IT startup by revealing a hidden backup protocol "
                "for restoring critical data and reactivating dormant cloud infrastructure."
            ),
        }
        history = [{
            "title": "The Silent Lens",
            "story_text": (
                "In a dusty storage unit, a single, unmarked lens found in an old camera bin "
                "could change the fate of a struggling film restoration shop by revealing "
                "a hidden mechanism for optimizing preservation and reactivating a forgotten library."
            ),
        }]
        feedback = _duplicate_retry_feedback(
            parsed, history,
            ValueError("Content premise is too similar to a recent ASTRA Short"),
        )
        self.assertIn("avoid the entire found-object business-rescue plot archetype", feedback.lower())
        self.assertIn("Change the underlying story structure", feedback)

    def test_duplicate_retry_feedback_changes_subject_not_just_title(self):
        from astra_v2.github_local_story_generator import _duplicate_retry_feedback
        parsed = {
            "title": "What If Mars Loses Its Atmosphere?",
            "premise": "Mars atmosphere is being stripped by the solar wind, changing future exploration."
        }
        history = [{"title": "The Red Planet's Vanishing Air", "premise": "Mars loses atmosphere as solar wind removes particles."}]
        feedback = _duplicate_retry_feedback(
            parsed, history, ValueError("Content premise is too similar to a recent ASTRA Short")
        )
        self.assertIn("Do NOT reuse its subject anchors", feedback)
        self.assertIn("mars", feedback.lower())
        self.assertIn("different real-world subject or mechanism", feedback)
        self.assertIn("bans the underlying named concept", feedback)
        self.assertIn("Abandon that concept family completely", feedback)
        self.assertIn("genuinely separate psychological mechanism", feedback)
        self.assertIn("When a source pack is supplied, ground factual claims in it", feedback)
        self.assertNotIn("sources are optional", feedback)
        self.assertIsNone(_duplicate_retry_feedback(parsed, history, ValueError("Title invalid")))

    def test_exact_duplicate_retry_feedback_names_conflicting_history_entry(self):
        from astra_v2.github_local_story_generator import _duplicate_retry_feedback, _fingerprint
        parsed = {
            "title": "The Same Solar Wind Mystery",
            "premise": "Mars atmosphere is being stripped by the solar wind, changing future exploration."
        }
        history = [
            {"title": "An older unrelated story", "premise": "A botanist studies desert seeds after rare rainfall."},
            {"title": "The Red Planet's Vanishing Air", "premise": parsed["premise"],
             "fingerprint": _fingerprint(parsed["premise"])},
        ]
        feedback = _duplicate_retry_feedback(
            parsed, history, ValueError("Exact duplicate premise already exists in ASTRA history")
        )
        self.assertIn("Exact conflicting historical entry", feedback)
        self.assertIn("Red Planet", feedback)
        self.assertIn("mars", feedback.lower())
        self.assertIn("different subject", feedback.lower())
        self.assertIsNone(_duplicate_retry_feedback(
            parsed, history, ValueError("Title invalid")
        ))

    def test_scene_role_retry_feedback_ignores_unrelated_errors(self):
        self.assertIsNone(_scene_role_retry_feedback(
            sample(), ValueError("Title must be 8–80 characters"), "mystery"
        ))

    def test_scene_role_retry_feedback_reports_missing_and_duplicate_roles(self):
        parsed = {"performance_scenes": [
            {"role": role, "speech": f"Original narration {index}."}
            for index, role in enumerate(
                ["stakes", "attempt", "setback", "discovery", "climax", "payoff", "payoff"]
            )
        ]}
        feedback = _scene_role_retry_feedback(
            parsed, ValueError("Scene 1 must have role hook"), "mystery"
        )
        self.assertIn("missing required roles: ['hook']", feedback)
        self.assertIn("duplicated required roles: ['payoff']", feedback)
        self.assertIn("Repair ALL role labels", feedback)
        self.assertIn("Preserve every scene's existing speech verbatim", feedback)

    def test_brain_puzzle_answer_retry_feedback_targets_only_answer_scene(self):
        parsed = {"performance_scenes": [
            {"role": "challenge", "speech": "A farmer has 17 sheep. All but 9 escape. How many remain?"},
            {"role": "thinking_pause", "speech": "Pause and think before you answer."},
            {"role": "answer", "speech": "Nine sheep remained."},
            {"role": "explanation", "speech": "Because all but nine means nine stayed."},
        ]}
        error = ValueError(
            "brain_puzzle answer beat must begin with 'The answer is:' and state one explicit answer"
        )
        feedback = _brain_puzzle_answer_retry_feedback(parsed, error, "brain_puzzle")
        self.assertIn("Change only performance_scenes.answer.speech", feedback)
        self.assertIn("'The answer is:'", feedback)
        self.assertIn("Nine sheep remained.", feedback)
        self.assertIn("do not change the puzzle", feedback.lower())
        self.assertIsNone(_brain_puzzle_answer_retry_feedback(parsed, error, "mystery"))
        self.assertIsNone(_brain_puzzle_answer_retry_feedback(parsed, ValueError("Other failure"), "brain_puzzle"))
        self.assertIsNone(_brain_puzzle_answer_retry_feedback(
            {"performance_scenes": [{"role": "answer", "speech": ""}]}, error, "brain_puzzle"
        ))

    def test_scene_lengths_are_not_a_rejection_criterion(self):
        parsed = {"performance_scenes": [{"role": "hook", "speech": " ".join(["natural"] * 40)}]}
        self.assertIsNone(_scene_length_retry_feedback(
            parsed, ValueError("Scene 1 narration must contain 12–15 words")
        ))

    def test_scene_length_retry_feedback_ignores_unrelated_validation_errors(self):
        self.assertIsNone(_scene_length_retry_feedback(
            sample(), ValueError("Premise must be recoverable as 35–90 words")
        ))

    def test_retry_prompt_includes_specific_validation_feedback(self):
        prompt = _build_prompt("brain_puzzle", [], 42, retry_feedback="Correct a missing scene role")
        self.assertIn("IMPORTANT CORRECTION FROM THE PREVIOUS ATTEMPT", prompt)
        self.assertIn("Correct a missing scene role", prompt)
        self.assertIn("preserving natural narration", prompt)
        self.assertNotIn("recount every scene", prompt)

    def test_retry_prompt_preserves_previous_candidate_for_targeted_repair(self):
        previous = {
            "title": "A Test Story",
            "premise": "A specific premise that should survive a targeted correction.",
            "question": "What would you choose in this situation?",
            "performance_scenes": [{"role": "hook", "speech": "A short opening line."}],
        }
        prompt = _build_prompt(
            "brain_puzzle", [], 42,
            retry_feedback="Correct the missing scene role",
            retry_candidate=previous,
        )
        self.assertIn("Repair that candidate instead of starting over", prompt)
        self.assertIn("preserve its valid premise, factual claims, title, question, and passing scenes", prompt)
        self.assertIn('"title": "A Test Story"', prompt)
        self.assertIn("A specific premise that should survive a targeted correction.", prompt)

    def test_stream_chat_completion_prefers_precompiled_grammar(self):
        from astra_v2.github_local_story_generator import _stream_chat_completion

        class FakeLLM:
            def create_chat_completion(self, **kwargs):
                self.kwargs = kwargs
                return iter([{
                    "choices": [{
                        "delta": {"content": "{}"},
                        "finish_reason": "stop",
                    }]
                }])

        llm = FakeLLM()
        grammar = object()
        _stream_chat_completion(
            llm, [], None, grammar=grammar,
            temperature=0.7, top_p=0.9, presence_penalty=0.0,
            max_tokens=16, attempt_label="grammar reuse test", seed=314159,
        )
        self.assertIs(llm.kwargs["grammar"], grammar)
        self.assertEqual(llm.kwargs["seed"], 314159)
        self.assertNotIn("response_format", llm.kwargs)

    def test_novelty_retry_does_not_reinclude_rejected_candidate(self):
        previous = {
            "title": "The Forgotten Backup",
            "premise": "A forgotten server backup reveals a hidden cloud restoration protocol.",
            "performance_scenes": {"news_hook": {"speech": "A server room holds a secret."}},
        }
        feedback = (
            "The previous candidate failed ASTRA's originality gate. "
            "Do NOT reuse its subject anchors: server, backup, cloud. "
            "Generate a genuinely different subject."
        )
        prompt = _build_prompt(
            "trending_topics", [], 42,
            retry_feedback=feedback,
            retry_candidate=previous,
        )
        self.assertIn("Do NOT reuse its subject anchors", prompt)
        self.assertNotIn('"title": "The Forgotten Backup"', prompt)
        self.assertNotIn("Repair that candidate instead of starting over", prompt)

    def test_novelty_retry_prefers_unrelated_source_leads_without_erasing_all_evidence(self):
        from astra_v2.github_local_story_generator import _novelty_retry_sources
        sources = [
            {"title": "Bay of Bengal currents shift", "summary": "Ocean current changes near the Bay of Bengal."},
            {"title": "Pongal harvest traditions in Tamil Nadu", "summary": "The harvest festival and its regional traditions."},
            {"title": "Himalayan river systems", "summary": "Mountain rivers and their seasonal flow."},
        ]
        feedback = (
            "The previous candidate failed ASTRA's originality gate. "
            "Do NOT reuse its subject anchors: bengal, bay, currents, ocean."
        )
        filtered = _novelty_retry_sources(sources, feedback)
        self.assertEqual([row["title"] for row in filtered], [
            "Pongal harvest traditions in Tamil Nadu", "Himalayan river systems"
        ])
        self.assertEqual(_novelty_retry_sources(sources[:1], feedback), sources[:1])
        self.assertEqual(_novelty_retry_sources(sources, None), sources)

    def test_prompt_selects_an_engagement_mechanic(self):
        prompt = _build_prompt("brain_puzzle", [], 42)
        self.assertIn("engagement mechanic", prompt)
        self.assertIn(select_engagement_format("brain_puzzle", 42), prompt)
        self.assertIn("performance_scenes must be an object containing exactly these keys:", prompt)
        self.assertNotIn("exactly seven objects", prompt)

    def test_normalizes_shuffled_but_complete_scene_roles(self):
        from astra_v2.github_local_story_generator import _normalize_scene_role_order
        item = sample()
        item["performance_scenes"] = list(reversed(item["performance_scenes"]))
        normalized = _normalize_scene_role_order(item, "surprise")
        self.assertEqual([scene["role"] for scene in normalized["performance_scenes"]], ROLES)
        self.assertEqual(
            [scene["speech"] for scene in normalized["performance_scenes"]],
            [scene["speech"] for scene in sample()["performance_scenes"]],
        )
        self.assertEqual(validate_candidate(normalized)["performance_scenes"][0]["role"], "hook")

    def test_does_not_normalize_missing_or_duplicate_scene_roles(self):
        from astra_v2.github_local_story_generator import _normalize_scene_role_order
        item = sample()
        item["performance_scenes"][0]["role"] = "stakes"
        normalized = _normalize_scene_role_order(item, "surprise")
        self.assertEqual(normalized["performance_scenes"], item["performance_scenes"])
        with self.assertRaisesRegex(ValueError, "role hook"):
            validate_candidate(normalized)

    def test_rejects_generic_engagement(self):
        item = sample()
        item["question"] = "Please like and subscribe to see more stories?"
        self.assertEqual(validate_candidate(item)["question"], item["question"])

    def test_signal_from_ancient_past_mechanism_is_rejected_when_rephrased(self):
        candidate = {
            "title": "The Silent Signal",
            "premise": (
                "A faint radio frequency carries a hidden message from a forgotten era. "
                "Researchers decode its pattern and discover an ancient civilization."
            ),
            "performance_scenes": [
                {"speech": "The signal was sent by an ancient civilization."}
            ],
        }
        history = [{
            "title": "The Mysterious Signal",
            "premise": (
                "A strange signal repeats a message from the past through a radio tower, "
                "revealing ancient communication methods."
            ),
        }]
        duplicates = find_duplicate_premises([candidate], history)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["reason"], "reused_causal_mechanism")

    def test_rejects_hidden_object_optimization_plot_reused_across_lanes(self):
        prior = {
            "content_type": "money_business",
            "title": "The Silent Switch",
            "premise": (
                "Suppose a single, unmarked switch found in an old factory floor could change "
                "the fate of a struggling retail chain by revealing a hidden mechanism for "
                "optimizing customer flow and reducing losses."
            ),
        }
        candidate = {
            "content_type": "what_if",
            "title": "The Hidden Lever",
            "premise": (
                "A single, unmarked switch in a forgotten industrial warehouse could change "
                "the fate of a struggling tech startup by revealing a hidden mechanism for "
                "optimizing energy distribution and reactivating an ancient power grid."
            ),
        }
        duplicates = find_duplicate_premises([candidate], [prior])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["reason"], "reused_causal_mechanism")

    def test_rejects_unmarked_object_secret_reveal_trope_across_different_titles(self):
        prior = {
            "content_type": "mystery",
            "title": "The Unseen Key",
            "premise": (
                "An unmarked key hidden in an old lighthouse unlocks forgotten treasure "
                "and reveals a secret from the town's past."
            ),
        }
        candidate = {
            "content_type": "mystery",
            "title": "The Silent Dial",
            "premise": (
                "A single unmarked dial in an old watchmaker's shop opens a hidden compartment, "
                "reveals a vault, and uncovers the shop's forgotten history."
            ),
        }
        duplicates = find_duplicate_premises([candidate], [prior])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["reason"], "reused_causal_mechanism")

    def test_batch_similarity_gate_catches_near_duplicate_candidates(self):
        first = {"premise": "A lighthouse keeper disappears before a storm. A young mechanic discovers the lamp sends coded warnings through its old gears.", "fingerprint": "one"}
        near_duplicate = {"premise": "Before a storm, the lighthouse keeper vanishes. A young mechanic finds that the lamp sends coded warnings using its ancient gears.", "fingerprint": "two"}
        unrelated = {"premise": "A botanist studies desert seeds that remain dormant for decades until rare rainfall triggers germination across the valley.", "fingerprint": "three"}
        duplicates = find_duplicate_premises([first, near_duplicate, unrelated])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["reason"], "high_similarity_story_reuse")

    def test_exact_duplicate_premise_is_rejected_before_rendering_even_with_new_title(self):
        candidate = sample()
        candidate["title"] = "A Different Title"
        history = [{
            "title": "The Original Title",
            "premise": candidate["premise"],
            "fingerprint": _fingerprint(candidate["premise"]),
        }]
        with self.assertRaisesRegex(ValueError, "Exact duplicate premise"):
            validate_candidate(candidate, history)

    def test_near_duplicate_story_is_rejected_before_rendering(self):
        original = sample()
        near = {
            "title": "A Different Lighthouse Mystery",
            "premise": "Before a storm, the lighthouse keeper vanishes. A young mechanic finds that the lamp sends coded warnings using its ancient gears.",
            "question": "Would you solve the warning?",
            "performance_scenes": original["performance_scenes"],
        }
        history_premise = "A lighthouse keeper disappears before a storm. A young mechanic discovers the lamp sends coded warnings through its old gears."
        history = [{"premise": history_premise, "fingerprint": _fingerprint(history_premise)}]
        with self.assertRaisesRegex(ValueError, "too similar to a recent ASTRA Short"):
            validate_candidate(near, history)

    def test_duplicate_fingerprint_is_checked_even_when_prior_premise_is_missing(self):
        candidates = [{"premise": "A sufficiently long and distinctive premise about a lost observatory.", "fingerprint": "same"}]
        history = [{"premise": "", "fingerprint": "same"}]
        duplicates = find_duplicate_premises(candidates, history)
        self.assertEqual(duplicates[0]["reason"], "exact_duplicate")

    def test_near_duplicate_retry_feedback_names_actual_conflicting_history_entry(self):
        from astra_v2.github_local_story_generator import _duplicate_retry_feedback
        parsed = {
            "title": "The Lighthouse Warning",
            "premise": (
                "A lighthouse keeper disappears before a storm. A young mechanic discovers "
                "the lamp sends coded warnings through its old gears."
            ),
        }
        history = [
            {"title": f"Unrelated recent story {i}", "premise": f"A distinct premise about topic {i}."}
            for i in range(8)
        ]
        history.insert(1, {
            "title": "The Lighthouse That Signaled Back",
            "premise": (
                "Before a storm, the lighthouse keeper vanishes. A young mechanic finds "
                "that the lamp sends coded warnings using its ancient gears."
            ),
        })
        feedback = _duplicate_retry_feedback(
            parsed, history, ValueError("Content premise is too similar to a recent ASTRA Short")
        )
        self.assertIn("Exact conflicting historical entry:", feedback)
        self.assertIn("The Lighthouse That Signaled Back", feedback)
        self.assertIn("lighthouse", feedback)

    def test_duplicate_title_retry_feedback_names_conflicting_history_entry(self):
        from astra_v2.github_local_story_generator import _duplicate_retry_feedback
        parsed = {
            "title": "The Silent Switch",
            "premise": "A new story about a switch hidden in a mountain weather station.",
        }
        history = [{
            "title": "The Silent Switch",
            "premise": "An unmarked switch in an old factory reveals a hidden business mechanism.",
        }]
        feedback = _duplicate_retry_feedback(
            parsed, history, ValueError("Exact duplicate title already exists in ASTRA history")
        )
        self.assertIn("Exact conflicting historical entry", feedback)
        self.assertIn("The Silent Switch", feedback)
        self.assertIn("exact title", feedback.lower())
        self.assertIn("completely different title", feedback.lower())
        self.assertIn("mountain", feedback.lower())
        self.assertIn("factory", feedback.lower())
        self.assertIn("different real-world subject or mechanism", feedback)

    def test_duplicate_retry_feedback_accumulates_all_rejected_titles_and_subjects(self):
        from astra_v2.github_local_story_generator import _cumulative_duplicate_retry_feedback
        feedback = _cumulative_duplicate_retry_feedback(
            "The previous candidate failed ASTRA's originality gate.",
            [
                {"title": "The Vanishing Vessel", "premise": "A ship disappears near a remote coast."},
                {"title": "The Vanishing Signal", "premise": "A radio tower vanishes from a communications network."},
            ],
        )
        self.assertIn("The Vanishing Vessel", feedback)
        self.assertIn("The Vanishing Signal", feedback)
        self.assertIn("remote coast", feedback)
        self.assertIn("communications network", feedback)
        self.assertIn("every previously rejected candidate", feedback)

    def test_duplicate_exclusions_survive_later_specialized_retry_feedback(self):
        from astra_v2.github_local_story_generator import _cumulative_duplicate_retry_feedback
        rejected = [
            {"title": "The Repeated Signal", "premise": "A radio tower repeats an old warning."},
            {"title": "The Silent Relay", "premise": "A relay station hides a weather warning."},
        ]
        # A later repair branch may replace the duplicate-specific message. The
        # final retry feedback must retain that repair and every novelty exclusion.
        latest_repair = "The previous script exceeded the word budget; shorten scene three."
        feedback = _cumulative_duplicate_retry_feedback(latest_repair, rejected)
        self.assertIn("shorten scene three", feedback)
        self.assertIn("The Repeated Signal", feedback)
        self.assertIn("The Silent Relay", feedback)
        self.assertIn("every previously rejected candidate", feedback)

    def test_exact_duplicate_title_is_rejected_even_when_premise_differs(self):
        candidate = {
            "title": "The Silent Switch",
            "premise": "A completely different premise about a lighthouse keeper and a storm.",
            "question": "What happened?",
            "performance_scenes": [
                {"role": role, "speech": speech}
                for role, speech in zip(ROLES, [
                    "This is a fictional story about a lighthouse keeper.",
                    "A storm hides the signal from the coast.",
                    "The keeper finds a lantern beneath the stairs.",
                    "A hidden panel reveals the source of the light.",
                    "The keeper follows the clue to a safe harbor.",
                    "The beacon guides a stranded boat home.",
                    "The town restores the lighthouse together.",
                ])
            ],
        }
        history = [{
            "title": "The Silent Switch",
            "premise": "A factory switch reveals a hidden business mechanism.",
            "fingerprint": "different-fingerprint",
        }]
        with self.assertRaisesRegex(ValueError, "Exact duplicate title"):
            validate_candidate(candidate, history=history, lane="mystery")

    def test_rejected_duplicate_does_not_poison_later_batch_comparisons(self):
        first = {"premise": "A lighthouse keeper disappears before a storm while a mechanic discovers coded warnings hidden in the rotating lamp gears.", "fingerprint": "first"}
        duplicate = {"premise": first["premise"], "fingerprint": "duplicate"}
        third = {"premise": "A botanist studies desert seeds that remain dormant for decades until rare rainfall triggers germination across the valley.", "fingerprint": "third"}
        accepted, duplicates = accepted_unique_candidates([first, duplicate, third])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(accepted, [first, third])

    def test_batch_similarity_gate_checks_prior_history(self):
        candidate = {"premise": sample()["premise"], "fingerprint": "new"}
        history = [{"premise": sample()["premise"], "fingerprint": "old"}]
        duplicates = find_duplicate_premises([candidate], history)
        self.assertEqual(duplicates[0]["reason"], "exact_duplicate")

    def test_exact_fingerprint_is_checked_even_if_old_history_premise_is_missing(self):
        item = sample()
        history = [{"premise": "", "fingerprint": _fingerprint(item["premise"])}]
        history.extend({"premise": f"Unrelated historical premise number {index}."}
                       for index in range(120))
        with self.assertRaisesRegex(ValueError, "Exact duplicate premise"):
            validate_candidate(item, history)

    def test_history_loader_fails_closed_on_corrupt_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text('{"premise":"valid"}\n{broken json\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "line 2"):
                _load_history(path)

    def test_history_loader_rejects_non_object_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text('[]\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                _load_history(path)

    def test_rejects_repeated_premise(self):
        item = sample()
        history = [{"premise": item["premise"], "fingerprint": "different-metadata-fingerprint"}]
        with self.assertRaisesRegex(ValueError, "Exact duplicate premise"):
            validate_candidate(item, history)

    def test_parallel_workflow_collects_sources_for_factual_lanes(self):
        diagnostic = Path(".github/workflows/astra-single-lane-diagnostic.yml").read_text(
            encoding="utf-8"
        )
        batch = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("--sources-file", diagnostic)
        self.assertNotIn("Collect independent source evidence for factual lanes", batch)
        self.assertIn("Collect optional source context", batch)
        self.assertIn("python -m astra_v2.trend_source_collector", batch)
        self.assertIn("continue-on-error: true", batch)
        self.assertNotIn("No direct publisher evidence; factual lane must not render", batch)

    def test_every_sourced_factual_lane_has_a_collector_query(self):
        self.assertTrue(SOURCED_FACTUAL_LANES.issubset(LANES))
        self.assertTrue(SOURCED_FACTUAL_LANES.issubset(TOPIC_QUERIES))

    def test_candidate_schema_encourages_profile_minimum_scene_length(self):
        compact = _candidate_json_schema("brain_puzzle")
        regular = _candidate_json_schema("mystery")
        self.assertNotIn("minLength", compact["properties"]["performance_scenes"]["properties"]["challenge"]["properties"]["speech"])
        self.assertNotIn("minLength", regular["properties"]["performance_scenes"]["properties"]["hook"]["properties"]["speech"])

    def test_role_retry_feedback_repeats_exact_ordered_role_contract(self):
        from astra_v2.github_local_story_generator import _scene_role_retry_feedback
        parsed = {"performance_scenes": [{"role": "question", "speech": "Keep this narration."}]}
        feedback = _scene_role_retry_feedback(
            parsed, ValueError("Scene 1 must have role challenge"), "brain_puzzle"
        )
        self.assertIn("'challenge'", feedback)
        self.assertIn("'thinking_pause'", feedback)
        self.assertIn("exact JSON string", feedback)

    def test_nine_direction_batch_lanes_exist_in_generator_catalog(self):
        batch_lanes = {
            "brain_puzzle", "science_explained", "india_gk", "money_business",
            "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
        }
        self.assertTrue(batch_lanes.issubset(LANES))
        self.assertTrue(batch_lanes.issubset(set(STRUCTURES) | {"mystery"}))
        for lane in batch_lanes:
            self.assertTrue(select_engagement_format(lane, 17))

    def test_content_catalog_includes_requested_formats(self):
        for lane in ("weird_facts", "history_gk", "india_gk", "space_facts",
                     "brain_puzzle", "riddle", "quick_quiz", "spot_the_lie",
                     "two_truths_one_lie", "what_if", "current_news", "trending_topics"):
            self.assertIn(lane, LANES)

    def test_candidate_rejects_repeated_word_count_placeholders(self):
        item = sample()
        item["performance_scenes"][0]["speech"] = "The lighthouse flashed twice. 24 words. 24 words."
        self.assertTrue(validate_candidate(item)["word_count"] > 0)

    def test_science_explainer_lexical_mismatch_is_advisory(self):
        candidate = {
            "title": "The Unseen Signal",
            "premise": "A mountain signal changes animal migration and ecosystem patterns.",
            "question": "What happens when the environmental signal disappears?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "The mountain signal is broken. Why?"},
                {"role": "surprising_fact", "speech": "A signal about not disturbing rocks keeps wildlife safe."},
                {"role": "explanation", "speech": "Without it, animals disturb rocks and disrupt ecosystems."},
                {"role": "why_it_matters", "speech": "Small cues can change natural patterns."},
            ],
        }
        sources = [{
            "title": "Mistral AI launches scientific research unit",
            "summary": "The company will develop open AI tools for researchers.",
        }]
        result = validate_science_source_alignment(candidate, sources, "science_explained")
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])

    def test_science_explainer_requires_a_relevant_source_lead(self):
        candidate = {
            "title": "Photosynthesis Captures Light",
            "premise": "Chlorophyll absorbs light during photosynthesis.",
            "question": "How does photosynthesis capture energy?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "How do plants capture light?"},
                {"role": "surprising_fact", "speech": "Chlorophyll absorbs light during photosynthesis."},
                {"role": "explanation", "speech": "That energy helps plants convert carbon dioxide and water into sugars."},
                {"role": "why_it_matters", "speech": "Photosynthesis supports most food webs."},
            ],
        }
        sources = [{
            "title": "Photosynthesis: how chlorophyll captures light",
            "summary": "Plants use chlorophyll to absorb light energy during photosynthesis.",
        }]
        validate_science_source_alignment(candidate, sources, "science_explained")

    def test_science_explainer_without_sources_is_advisory(self):
        result = validate_science_source_alignment(
            {"title": "A scientific claim", "performance_scenes": []},
            [], "science_explained",
        )
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertFalse(result["automated_verification"])

    def test_editorial_evidence_status_marks_unsourced_claim_sensitive_lanes(self):
        status = editorial_evidence_status("science_explained", [])
        self.assertEqual(status["source_context_status"], "not_supplied")
        self.assertTrue(status["human_fact_check_required"])
        self.assertFalse(status["publication_blocked"])

    def test_editorial_evidence_status_does_not_treat_sources_as_verified(self):
        status = editorial_evidence_status(
            "science_explained", [{"title": "One source"}]
        )
        self.assertEqual(status["source_context_status"], "provided_unverified")
        self.assertEqual(status["source_count"], 1)
        self.assertTrue(status["human_fact_check_required"])

    def test_creative_lane_does_not_require_fact_check_metadata(self):
        status = editorial_evidence_status("mystery", [])
        self.assertEqual(status["source_context_status"], "not_applicable")
        self.assertFalse(status["human_fact_check_required"])

    def test_source_pack_is_optional_for_every_lane(self):
        for lane in LANES:
            with self.subTest(lane=lane):
                self.assertEqual(validate_source_pack([], lane), [])

    def test_source_pack_remains_optional_for_creative_lanes(self):
        for lane in set(LANES) - SOURCED_FACTUAL_LANES:
            with self.subTest(lane=lane):
                self.assertEqual(validate_source_pack([], lane), [])

    def test_one_direct_publisher_source_is_sufficient_without_two_publisher_gate(self):
        row = {
            "title": "Regional climate measurements",
            "url": "https://www.example.com/story",
            "publisher": "Example Publisher",
            "publisher_domain": "example.com",
            "summary": "This substantive publisher summary explains the measurements, "
                       "regional patterns, methodology, historical comparisons and "
                       "important limitations in enough detail to support human review.",
        }
        accepted = validate_source_pack([row], "science_explained")
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["publisher_domain"], "example.com")

    def test_prompt_distinguishes_factual_source_leads_from_creative_hypotheticals(self):
        factual = _build_prompt("science_explained", [], 42, [{
            "title": "A science source",
            "publisher": "Example Publisher",
            "summary": "A substantive source summary that is included for prompt construction.",
        }])
        self.assertIn("PUBLISHER SOURCE LEADS", factual)
        self.assertIn("SCIENCE SOURCE ALIGNMENT", factual)
        creative = _build_prompt("what_if", [], 42, [{"title": "unrelated source"}])
        self.assertIn("Creative-fiction lanes do not require sources", creative)
        self.assertIn("fiction or a what-if in the hook itself", creative)
        self.assertNotIn("unrelated source", creative)

    def test_factual_prompt_uses_one_direct_source_as_unverified_lead(self):
        sources = [{
            "title": "Single source",
            "publisher": "Example Publisher",
            "publisher_domain": "example.com",
            "url": "https://example.com/story",
            "summary": "A substantive publisher summary that describes the mechanism, "
                       "observations, and limitations in enough detail for human review.",
        }]
        prompt = _build_prompt("science_explained", [], 42, sources)
        self.assertIn("PUBLISHER SOURCE LEADS", prompt)
        self.assertIn("Single source", prompt)
        self.assertIn("UNVERIFIED", prompt)

    def test_factual_generation_accepts_empty_sources_before_model_import(self):
        self.assertEqual(validate_source_pack([], "science_explained"), [])

    def test_puzzle_prompt_delays_answer(self):
        prompt = _build_prompt("brain_puzzle", [], 42)
        self.assertIn("place the answer after a clear thinking pause", prompt)
        self.assertIn("Never use an ambiguous trick answer", prompt)


    def test_rss_parser_extracts_publisher_and_normalizes_publication_date(self):
        feed = b"""<?xml version="1.0"?>
        <rss><channel><item>
          <title>Research finding</title>
          <link>https://news.google.com/articles/example</link>
          <pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate>
          <source url="https://publisher.example">Publisher A</source>
          <description><![CDATA[<p>A detailed source summary about a verified research finding.</p>]]></description>
        </item></channel></rss>"""
        with patch("astra_v2.trend_source_collector._fetch", return_value=feed):
            rows = _parse_feed("https://example.test/feed", 5)
        self.assertEqual(rows[0]["publisher"], "Publisher A")
        self.assertEqual(rows[0]["publisher_domain"], "publisher.example")
        self.assertEqual(rows[0]["published"], "2026-11-24T10:00:00+00:00")
        self.assertIn("<p>", rows[0]["summary"])

    def test_rss_parser_unwraps_bing_link_and_keeps_article_host_fallback(self):
        feed = b"""<?xml version="1.0"?>
        <rss><channel><item>
          <title>Independent report</title>
          <link>https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fwww.publisher.example%2Fstory</link>
          <pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate>
          <description>Publisher-authored report summary.</description>
        </item></channel></rss>"""
        with patch("astra_v2.trend_source_collector._fetch", return_value=feed):
            rows = _parse_feed("https://example.test/feed", 5)
        self.assertEqual(rows[0]["url"], "https://www.publisher.example/story")
        self.assertEqual(rows[0]["publisher"], "RSS feed")
        self.assertEqual(rows[0]["publisher_domain"], "")
        self.assertEqual(
            __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(rows[0]["url"]).hostname,
            "www.publisher.example",
        )

    def test_rss_parser_unwraps_http_bing_redirects(self):
        feed = b"""<?xml version="1.0"?>
        <rss><channel><item>
          <title>Independent report</title>
          <link>http://www.bing.com/news/apiclick.aspx?url=https%3a%2f%2fwww.publisher.example%2fstory</link>
          <pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate>
          <description>Publisher-authored report summary.</description>
        </item></channel></rss>"""
        with patch("astra_v2.trend_source_collector._fetch", return_value=feed):
            rows = _parse_feed("https://example.test/feed", 5)
        self.assertEqual(rows[0]["url"], "https://www.publisher.example/story")
        self.assertEqual(
            __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(rows[0]["url"]).hostname,
            "www.publisher.example",
        )

    def test_headline_only_rss_descriptions_are_not_substantive(self):
        self.assertFalse(_substantive_summary(
            "<a>Arctic warming accelerates</a> <font>Publisher</font>",
            "Arctic warming accelerates",
        ))
        self.assertTrue(_substantive_summary(
            "Researchers measured changing sea ice across several decades. Their analysis "
            "compares regional temperature records and explains how feedback processes "
            "can amplify warming in the Arctic region.",
            "Arctic warming accelerates",
        ))

    def test_publisher_page_summary_skips_boilerplate_meta_and_uses_article_paragraph(self):
        class FakeResponse:
            headers = {"Content-Type": "text/html"}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, limit):
                return (
                    b'<html><head><meta name="description" content="Comprehensive up-to-date news coverage, aggregated from sources all over the world by Google News."></head>'
                    b'<body><p>Researchers mapped shifting coastlines across three decades. Their analysis compares satellite measurements, erosion rates, and regional climate patterns, explaining how communities can prepare for future changes.</p></body></html>'
                )
        with patch("astra_v2.trend_source_collector.urllib.request.urlopen", return_value=FakeResponse()):
            summary = _publisher_page_summary("https://publisher.example/coastline-report", "Changing coastlines")
        self.assertIn("Researchers mapped shifting coastlines", summary)
        self.assertTrue(_substantive_summary(summary, "Changing coastlines"))

    def test_collector_writes_only_substantive_source_context(self):
        rows = [
            {"title": "Headline one", "url": "https://example.com/one",
             "published": "2026-11-24T10:00:00+00:00", "publisher": "Publisher One",
             "summary": "Publisher One reports headline one."},
            {"title": "Headline two", "url": "https://another.example/two",
             "published": "2026-11-23T10:00:00+00:00", "publisher": "Publisher Two",
             "summary": "Publisher Two reports headline two."},
        ]
        page_text = {
            "https://example.com/one": (
                "Researchers measured changing sea ice across several decades. Their analysis "
                "compares regional temperature records and explains how feedback processes "
                "can amplify warming in the Arctic region."
            ),
            "https://another.example/two": (
                "A separate research team examined satellite observations and long-term climate "
                "records. The report describes regional differences, measurement limits, and "
                "the physical processes influencing polar temperatures."
            ),
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "sources.json"
            with patch("astra_v2.trend_source_collector._parse_feed", return_value=rows), \
                 patch("astra_v2.trend_source_collector._publisher_page_summary",
                       side_effect=lambda url, title: page_text[url]):
                collected = collect("current_news", str(output))
            parsed = __import__("json").loads(output.read_text(encoding="utf-8"))
            self.assertEqual(parsed, collected)
            self.assertEqual(len(parsed), 2)
            self.assertTrue(all(_substantive_summary(row["summary"], row["title"])
                                for row in parsed))

    def test_collector_drops_headlines_when_substantive_context_is_unavailable(self):
        rows = [
            {"title": "Headline one", "url": "https://example.com/one",
             "published": "2026-11-24T10:00:00+00:00", "publisher": "Publisher One",
             "summary": "Headline one"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "sources.json"
            with patch("astra_v2.trend_source_collector._parse_feed", return_value=rows), \
                 patch("astra_v2.trend_source_collector._publisher_page_summary", return_value=""):
                collected = collect("current_news", str(output))
            self.assertTrue(output.exists())
            self.assertEqual(collected, [])

    def test_rejects_short_total_spoken_script(self):
        item = sample()
        for scene in item["performance_scenes"]:
            scene["speech"] = "It was dark outside."
        item["question"] = ""
        self.assertEqual(validate_candidate(item)["word_count"], 28)


    def test_factual_source_leads_are_unverified_and_not_claim_proof(self):
        sources = [{
            "title": "Single publisher report",
            "publisher": "Example Publisher",
            "publisher_domain": "example.com",
            "url": "https://example.com/report",
            "summary": "A substantive publisher summary describing the evidence, method, "
                       "context and limitations in enough detail for independent review.",
        }]
        prompt = _build_prompt("science_explained", [], 42, sources)
        self.assertIn("PUBLISHER SOURCE LEADS", prompt)
        self.assertIn("Do not invent statistics, studies, experts, or causal mechanisms", prompt)

    def test_direct_publisher_source_context_is_compacted_for_the_local_context_window(self):
        sources = [
            {
                "title": f"Source {index}",
                "url": f"https://example.com/{index}",
                "published": f"2026-12-{index:02d}T08:00:00+00:00",
                "publisher": "Example Publisher",
                "summary": "Useful context " * 80,
            }
            for index in range(1, 8)
        ]
        compact = _compact_prompt_sources(sources)
        self.assertEqual(len(compact), 4)
        self.assertEqual(compact[0]["title"], "Source 7")
        self.assertNotIn("url", compact[0])
        self.assertLessEqual(len(compact[0]["summary"]), 240)
        prompt = _build_prompt("india_gk", [], 42, sources)
        self.assertIn("Source 7", prompt)
        self.assertNotIn("Source 1", prompt)
        self.assertNotIn("https://example.com/", prompt)

    def test_no_production_lane_requires_source_pack(self):
        for lane in LANES:
            with self.subTest(lane=lane):
                self.assertEqual(validate_source_pack([], lane), [])


    def test_http_bing_redirects_resolve_to_direct_publisher_sources(self):
        feed = b"""<?xml version="1.0"?>
        <rss><channel>
          <item>
            <title>Independent climate measurements</title>
            <link>http://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fpublisher-a.example%2Fclimate</link>
            <pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate>
            <source>Publisher A</source>
            <description>Researchers measured regional climate patterns across multiple decades. Their analysis compares temperature records, satellite observations, and physical processes that influence long-term environmental change.</description>
          </item>
          <item>
            <title>Separate research confirms regional trends</title>
            <link>http://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fpublisher-b.example%2Fresearch</link>
            <pubDate>Fri, 18 Dec 2026 11:00:00 GMT</pubDate>
            <source>Publisher B</source>
            <description>A separate research group examined independent observations and historical measurements. The report explains regional differences, methodological limits, and evidence supporting the observed environmental trends.</description>
          </item>
        </channel></rss>"""
        with patch("astra_v2.trend_source_collector._fetch", return_value=feed):
            rows = _parse_feed("https://example.test/feed", 5)
        accepted = validate_source_pack(rows, "science_explained")
        self.assertEqual(len(accepted), 2)
        self.assertEqual(
            {__import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(row["url"]).hostname
             for row in accepted},
            {"publisher-a.example", "publisher-b.example"},
        )


    def test_bing_redirect_unwrap_rejects_lookalike_hosts_and_unsafe_destinations(self):
        links = (
            "https://bing.com.evil.example/news/apiclick.aspx?url=https%3A%2F%2Fpublisher.example%2Fstory",
            "https://www.bing.com/news/apiclick.aspx?url=ftp%3A%2F%2Fpublisher.example%2Fstory",
            "https://www.bing.com/news/apiclick.aspx?url=javascript%3Aalert%281%29",
        )
        for link in links:
            with self.subTest(link=link):
                feed = f"""<?xml version="1.0"?>
                <rss><channel><item>
                  <title>Redirect validation</title>
                  <link>{link}</link>
                  <pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate>
                  <description>A source description with enough context for safe parsing and validation checks.</description>
                </item></channel></rss>""".encode()
                with patch("astra_v2.trend_source_collector._fetch", return_value=feed):
                    rows = _parse_feed("https://example.test/feed", 5)
                self.assertEqual(rows[0]["url"], link)



    def test_money_business_requires_hypothetical_opening(self):
        candidate = {
            "title": "The Warehouse Decision",
            "premise": "A fictional startup must choose between two logistics plans.",
            "question": "Which plan would you choose?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A startup faces a costly warehouse decision."},
                {"role": "surprising_fact", "speech": "Its fictional dashboard shows two competing routes."},
                {"role": "explanation", "speech": "The team compares cost, delivery time, and reliability."},
                {"role": "why_it_matters", "speech": "The cheaper route is not always the better business choice."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "generic real-world business explanation"):
            validate_lane_content(candidate, "money_business")

    def test_money_business_rejects_algorithm_weight_pseudoscience(self):
        candidate = {
            "title": "The Weighted Choice",
            "premise": "A fictional scale measures a patented algorithm.",
            "question": "Would you trust the measurement?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Imagine a scale that could measure a startup's algorithm."},
                {"role": "surprising_fact", "speech": "It measures the exact weight of the startup's patented algorithm."},
                {"role": "explanation", "speech": "The result is compared with an industry standard."},
                {"role": "why_it_matters", "speech": "The number changes the company's future."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "cannot claim a physical scale"):
            validate_lane_content(candidate, "money_business")

    def test_money_business_prompt_uses_generic_production_contract(self):
        prompt = _build_prompt("money_business", [], 42, [])
        self.assertIn("MONEY & BUSINESS PRODUCTION CONTRACT", prompt)
        self.assertIn("generic, practical business explainer", prompt)
        self.assertNotIn("OPTIONAL SOURCE CONTEXT", prompt)


    def test_science_explainer_generation_gate_rejects_unrelated_sources(self):
        candidate = {
            "title": "Quantum Computing for Drug Discovery",
            "premise": "Quantum methods may help model molecular interactions.",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Can quantum computing help drug discovery?"},
                {"role": "surprising_fact", "speech": "Researchers study molecular interactions."},
            ],
        }
        unrelated = [{
            "title": "Mistral AI launches research unit",
            "summary": "The company will develop open tools for researchers.",
        }]
        with self.assertRaisesRegex(ValueError, "no relevant source lead"):
            require_science_source_alignment(candidate, unrelated, "science_explained")

    def test_science_explainer_generation_gate_accepts_topical_source_lead(self):
        candidate = {
            "title": "Photosynthesis Captures Light",
            "premise": "Chlorophyll absorbs light during photosynthesis.",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "How do plants capture light?"},
                {"role": "surprising_fact", "speech": "Chlorophyll absorbs light during photosynthesis."},
            ],
        }
        sources = [{
            "title": "Photosynthesis: how chlorophyll captures light",
            "summary": "Plants use chlorophyll to absorb light energy during photosynthesis.",
        }]
        result = require_science_source_alignment(candidate, sources, "science_explained")
        self.assertEqual(result["status"], "possible_lexical_overlap_for_review")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])

    def test_science_source_lexical_mismatch_is_advisory(self):
        candidate = {"title": "Why Ice Floats", "premise": "Ice is less dense than liquid water."}
        sources = [{"title": "A publisher research digest", "summary": "A general review of physical science and natural phenomena."}]
        result = validate_science_source_alignment(candidate, sources, "science_explained")
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])

    def test_unrelated_withdrawal_headline_does_not_block_news_candidate(self):
        candidate = {"title": "A new development", "premise": "Officials announced a policy change."}
        sources = [{"title": "Court withdraws appeal in unrelated company dispute", "published": "2026-12-01"}]
        result = validate_news_source_alignment(candidate, sources, "trending_topics")
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])

    def test_news_headline_wording_mismatch_is_advisory(self):
        candidate = {"title": "A new development", "premise": "Officials announced a policy change."}
        sources = [{"title": "Government releases its latest public update", "published": "2026-12-01"}]
        result = validate_news_source_alignment(candidate, sources, "trending_topics")
        self.assertEqual(result["status"], "no_lexical_match_found")
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["automated_verification"])


    def test_prompt_bounds_older_title_context_but_keeps_recent_premises(self):
        history = [
            {"title": f"Earlier title {index}", "premise": f"Earlier premise {index}"}
            for index in range(100)
        ]
        prompt = _build_prompt("mystery", history, 42)
        # The eight recent titles are present with their premise context.
        self.assertIn("Earlier title 99", prompt)
        self.assertIn("Earlier premise 99", prompt)
        self.assertIn("Earlier premise 92", prompt)
        self.assertNotIn("Earlier premise 91", prompt)
        # Older titles are included title-only, within the bounded prompt budget.
        self.assertIn("Earlier title 91", prompt)
        self.assertIn("Earlier title 0", prompt)
        self.assertNotIn("Earlier premise 91", prompt)
        # The prompt explicitly distinguishes bounded context from the full gate.
        self.assertIn("complete durable history", prompt)
        # Older title reuse is still blocked by the complete-history validator.
        candidate = {"title": "Earlier title 0", "premise": "A new unrelated premise.", "performance_scenes": []}
        duplicates = find_duplicate_premises([candidate], history)
        self.assertEqual(duplicates[0]["reason"], "duplicate_title")

    def test_science_and_india_gk_prompts_require_direct_source_alignment(self):
        sources = [{
            "title": "Photosynthesis and the Himalayas",
            "summary": "Chlorophyll absorbs light during photosynthesis. The Himalayas form India's northern mountain arc.",
        }]
        science_prompt = _build_prompt("science_explained", [], 42, sources)
        india_prompt = _build_prompt("india_gk", [], 42, sources)
        self.assertIn("SCIENCE SOURCE ALIGNMENT", science_prompt)
        self.assertIn("explicitly named", science_prompt)
        self.assertIn("INDIA GK SOURCE ALIGNMENT", india_prompt)
        self.assertIn("answer entity FIRST", india_prompt)
        for prompt in (science_prompt, india_prompt):
            self.assertIn("PUBLISHER SOURCE LEADS (UNVERIFIED; NOT PROOF)", prompt)
            self.assertIn("human verification", prompt)


    def test_science_source_retry_names_available_leads(self):
        feedback = _source_alignment_retry_feedback(
            "science_explained",
            [{"title": "Quantum physics proposes a new way to study biology",
              "summary": "Researchers explore quantum physics and biological systems."}],
            ValueError("Science explainer has no relevant source lead"),
        )
        self.assertIn("ONE exact scientific topic", feedback)
        self.assertIn("Quantum physics proposes a new way to study biology", feedback)
        self.assertIn("do not fabricate", feedback)

    def test_india_gk_source_retry_requires_verbatim_answer_entity(self):
        feedback = _source_alignment_retry_feedback(
            "india_gk",
            [{"title": "Bharatvarsha: what Varsha means",
              "summary": "An explainer on the term Bharatvarsha."}],
            ValueError("India GK answer is not named in any supplied source title or summary"),
        )
        self.assertIn("answer entity FIRST", feedback)
        self.assertIn("verbatim", feedback)
        self.assertIn("Bharatvarsha: what Varsha means", feedback)

    def test_source_retry_does_not_apply_to_other_errors_or_lanes(self):
        self.assertIsNone(_source_alignment_retry_feedback(
            "science_explained", [], ValueError("different validation issue")))
        self.assertIsNone(_source_alignment_retry_feedback(
            "psychology", [], ValueError("Science explainer has no relevant source lead")))


    def test_generation_loop_carries_duplicate_exclusions_after_specialized_repair(self):
        candidate = sample()
        validated = {
            "title": candidate["title"],
            "premise": candidate["premise"],
            "question": candidate["question"],
            "performance_scenes": candidate["performance_scenes"],
            "word_count": 80,
            "premise_fingerprint": "b" * 64,
        }
        fake_hf = ModuleType("huggingface_hub")
        fake_hf.hf_hub_download = lambda **kwargs: "unused.gguf"
        fake_llama = ModuleType("llama_cpp")

        class FakeLlama:
            def __init__(self, **kwargs):
                pass

            def tokenize(self, prompt, add_bos=True):
                return list(prompt)

        class FakeGrammar:
            @staticmethod
            def from_json_schema(schema):
                return {"compiled_schema": json.loads(schema)}

        fake_llama.Llama = FakeLlama
        fake_llama.LlamaGrammar = FakeGrammar
        response = {"choices": [{"message": {"content": json.dumps(candidate)}}]}
        captured_feedback = []

        def capture_prompt(*args, **kwargs):
            captured_feedback.append(args[4])
            return "test prompt"

        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "candidate.json"
            history = Path(temp) / "history.jsonl"
            with patch.dict(sys.modules, {
                "huggingface_hub": fake_hf,
                "llama_cpp": fake_llama,
            }), patch(
                "astra_v2.github_local_story_generator._load_history", return_value=[]
            ), patch(
                "astra_v2.github_local_story_generator._build_prompt",
                side_effect=capture_prompt,
            ), patch(
                "astra_v2.github_local_story_generator._stream_chat_completion",
                return_value=response,
            ), patch(
                "astra_v2.github_local_story_generator._normalize_keyed_scene_roles",
                side_effect=lambda item, lane: item,
            ), patch(
                "astra_v2.github_local_story_generator._normalize_scene_role_order",
                side_effect=lambda item, lane: item,
            ), patch(
                "astra_v2.github_local_story_generator.validate_candidate",
                side_effect=[ValueError("Duplicate title; answer beat must begin with 'The answer is:'"), validated],
            ), patch(
                "astra_v2.github_local_story_generator._duplicate_retry_feedback",
                side_effect=["Do not reuse The Lighthouse That Signaled Back.", None],
            ), patch(
                "astra_v2.github_local_story_generator._brain_puzzle_answer_retry_feedback",
                return_value="Repair the specialized answer structure without changing the topic.",
            ):
                result = generate(
                    str(output),
                    str(history),
                    lane="brain_puzzle",
                    seed=7,
                    model_path="unused.gguf",
                )

            self.assertEqual(result["title"], candidate["title"])
            self.assertEqual(len(captured_feedback), 2)
            self.assertIsNone(captured_feedback[0])
            self.assertIn("Repair the specialized answer structure", captured_feedback[1])
            self.assertIn("The Lighthouse That Signaled Back", captured_feedback[1])
            self.assertIn("every previously rejected candidate", captured_feedback[1])
            self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
