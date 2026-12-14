import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from pathlib import Path

from astra_v2.github_local_story_generator import LANES, ROLES, STRUCTURES, STRUCTURE_NAMES, SCENARIO_ROLES, SOURCED_FACTUAL_LANES, ENGAGEMENT_FORMATS, OPENING_PATTERNS, _build_prompt, _candidate_json_schema, _candidate_response_format, _normalize_keyed_scene_roles, _fallback_title, _strip_reasoning_preamble, select_engagement_format, creative_direction, find_duplicate_premises, accepted_unique_candidates, validate_candidate, _scene_length_retry_feedback, _scene_role_retry_feedback, _question_retry_feedback, validate_source_pack, validate_news_source_alignment, _load_history, _fingerprint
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
    def test_news_alignment_rejects_ongoing_fight_after_latest_withdrawal(self):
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
        with self.assertRaisesRegex(ValueError, "News source action mismatch"):
            validate_news_source_alignment(candidate, sources, "trending_topics")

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
        self.assertEqual(seven_beat["properties"]["hook"]["properties"]["speech"]["minLength"], 68)
        self.assertEqual(four_beat["properties"]["challenge"]["properties"]["speech"]["minLength"], 110)

    def test_lane_schemas_require_compact_puzzle_and_news_roles(self):
        puzzle = _candidate_json_schema("brain_puzzle")["properties"]["performance_scenes"]
        news = _candidate_json_schema("trending_topics")["properties"]["performance_scenes"]
        self.assertEqual(puzzle["required"],
                         ["challenge", "thinking_pause", "answer", "explanation"])
        self.assertEqual(news["required"],
                         ["curiosity_hook", "unexpected_twist", "explanation", "why_it_matters"])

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

    def test_compact_puzzle_candidate_validates_with_four_beats(self):
        lines = [
            "A farmer starts with seventeen sheep, but all except nine escape overnight during a storm.",
            "Pause now and decide exactly how many sheep remain safely inside the farmer's field.",
            "The answer is nine, because all but nine means nine sheep stayed behind there.",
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
                {"role": "answer", "speech": "The answer is nine, because all but nine means nine sheep stayed behind there."},
                {"role": "explanation", "speech": "The wording tests whether you interpret the phrase instead of subtracting every sheep that escaped."},
            ],
        }
        result = validate_candidate(item, lane="brain_puzzle")
        self.assertEqual(result["performance_scenes"][0]["speech"], item["performance_scenes"][0]["speech"])

    def test_rejects_long_numeric_identifiers_in_narration(self):
        item = {
            "title": "The Number Behind the Door",
            "premise": "A fictional puzzle follows a strange number carved into an old door. The clues suggest it is a code, but the reveal explains why the digits matter and what the door hides.",
            "question": "What does the mysterious number reveal about the locked door?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A strange number appears on a locked door, and nobody knows who placed it there."},
                {"role": "unexpected_twist", "speech": "The inscription contains " + "1234567890" + "12, a long code connected to the missing key."},
                {"role": "explanation", "speech": "In this fictional puzzle, the code points toward a hidden compartment behind the old door."},
                {"role": "why_it_matters", "speech": "The final clue shows that the number was a map reference, not a password."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "long numeric identifier"):
            validate_candidate(item, lane="science_explained")

    def test_rejects_json_punctuation_leaked_into_scene_speech(self):
        item = {
            "title": "The Door With One Secret",
            "premise": "A fictional mystery begins when a locked door appears in an empty hallway. Each clue points toward a hidden room, but the final reveal changes what the characters believed about the building.",
            "question": "Would you open the door before learning who left the final clue?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A locked door appears in an empty hallway, with fresh footprints leading toward it."},
                {"role": "unexpected_twist", "speech": "A note beneath the handle reads 'do not enter'},"},
                {"role": "explanation", "speech": "In this fictional story, the warning was written by someone already inside the room."},
                {"role": "why_it_matters", "speech": "The final clue reveals that the hallway was built around the hidden room."},
            ],
        }
        with self.assertRaisesRegex(ValueError, "JSON punctuation"):
            validate_candidate(item, lane="science_explained")

    def test_prompt_prioritizes_natural_scene_lengths(self):
        prompt = _build_prompt("brain_puzzle", [], 42)
        self.assertIn("do not force equal-length scenes", prompt)
        self.assertIn("WORD-BUDGET RULE", prompt)
        self.assertIn("concise and natural (6–20 words)", prompt)
        self.assertNotIn("Each speech line must contain", prompt)
        self.assertNotIn("14–16 words in EACH scene", prompt)
        self.assertIn("Never invent real-world proof", prompt)
        self.assertIn("Never invent real-world studies, surveys, statistics", prompt)
        self.assertIn("source-free does not mean fabricated facts", prompt)
        self.assertIn("explicitly say 'imagine', 'what if', or 'in this fictional scenario'", prompt)
        self.assertIn("arbitrary long numbers", prompt)
        self.assertIn("Avoid generic AI defaults and repeated tropes", prompt)
        self.assertIn("LOKI THE GAME CHANGER", prompt)
        self.assertIn("concise and natural (6–20 words)", prompt)
        self.assertNotIn("question must contain 12–16 words", prompt)

    def test_batch_aggregator_does_not_require_research_source_packs(self):
        source = Path("astra_v2/caption_batch_aggregator.py").read_text(encoding="utf-8")
        self.assertNotIn("SOURCED_FACTUAL_LANES", source)
        self.assertNotIn("validate_source_pack", source)

    def test_publisher_duration_profile_accepts_longer_four_beat_script(self):
        from astra_v2.caption_duration_profiles import PUBLISHER_SHORT
        item = {
            "title": "The Sheep That Never Left the Barn",
            "premise": "A farmer believes several sheep escaped during a storm, but clues near the river suggest the missing animals may have been sheltered nearby. A neighbor offers an explanation that does not match the muddy tracks, forcing the farmer to investigate before deciding what happened.",
            "question": "Would you trust the neighbor, or follow the footprints to find the missing sheep?",
            "performance_scenes": [
                {"role": "challenge", "speech": "At sunset, a farmer counts seventeen sheep beside the old stone barn, then a sudden storm tears open the gate and scatters them while lightning flashes over the distant hills and fields."},
                {"role": "thinking_pause", "speech": "By sunrise, nine sheep remain inside, while muddy hoofprints cross the fields toward a narrow bridge above the swollen river beyond the village."},
                {"role": "answer", "speech": "An old neighbor insists the missing animals crossed safely, but the farmer notices fresh wool caught on broken fencing near the riverbank."},
                {"role": "explanation", "speech": "Following the trail, the farmer discovers the bridge is closed, and the nine sheep were sheltered inside a lower shed all night."},
            ],
        }
        result = validate_candidate(item, lane="brain_puzzle", duration_profile=PUBLISHER_SHORT)
        self.assertGreaterEqual(result["word_count"], 100)
        self.assertLessEqual(result["word_count"], 135)

    def test_publisher_duration_prompt_uses_longer_budget_without_changing_legacy(self):
        from astra_v2.caption_duration_profiles import PUBLISHER_SHORT
        legacy = _build_prompt("brain_puzzle", [], 42)
        publisher = _build_prompt("brain_puzzle", [], 42, duration_profile=PUBLISHER_SHORT)
        self.assertIn("65–85 words", legacy)
        self.assertIn("100–135 words", publisher)
        self.assertIn("110–124 words", publisher)
        self.assertNotIn("18–30 words", publisher)
        self.assertNotIn("12–15 words", publisher)

    def test_creative_direction_is_deterministic_and_varied(self):
        first = creative_direction("brain_puzzle", 12345)
        self.assertEqual(first, creative_direction("brain_puzzle", 12345))
        self.assertEqual(set(first), {"engagement_format", "tone", "opening_pattern", "payoff_type"})
        samples = [creative_direction("mystery", seed) for seed in range(100, 112)]
        self.assertGreater(len({row["tone"] for row in samples}), 1)
        self.assertGreater(len({row["opening_pattern"] for row in samples}), 1)
        self.assertGreater(len({row["payoff_type"] for row in samples}), 1)

    def test_news_and_trending_lanes_are_fiction_first_without_random_number_hooks(self):
        self.assertIn("fictional", LANES["trending_topics"].lower())
        self.assertIn("fictional_viral_scenario", ENGAGEMENT_FORMATS["trending_topics"])
        self.assertIn("fictional_news_scenario", ENGAGEMENT_FORMATS["current_news"])
        self.assertNotIn("unexpected_number", OPENING_PATTERNS)

    def test_entertainment_explainer_lanes_use_twist_roles(self):
        for lane in (
            "science_explained", "geography_gk", "psychology",
            "money_business", "what_if", "trending_topics",
        ):
            with self.subTest(lane=lane):
                self.assertEqual(STRUCTURES[lane], SCENARIO_ROLES)
                self.assertEqual(STRUCTURE_NAMES[lane], "scenario_twist_explanation")

    def test_prompt_never_exposes_internal_seed(self):
        seed = 49318751000111
        prompt = _build_prompt(
            "trending_topics", [], seed,
            duration_profile="publisher_short_50_60_v1",
        )
        self.assertNotIn(str(seed), prompt)
        self.assertNotIn("Creative seed:", prompt)
        self.assertIn("Do not use run IDs", prompt)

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
        feedback = _question_retry_feedback(
            parsed, ValueError("Audience engagement question must be 6–20 words and end with ?")
        )
        self.assertIn("currently has 4 words", feedback)
        self.assertIn("EXACTLY 14 spoken words", feedback)
        self.assertIn("Rewrite ONLY the question", feedback)

    def test_question_retry_feedback_repairs_missing_question_mark(self):
        parsed = {"question": "Which outcome would you predict after seeing these unusual results in the next experiment today"}
        feedback = _question_retry_feedback(
            parsed, ValueError("Audience engagement question must be 6–20 words and end with ?")
        )
        self.assertIn("valid 15-word count", feedback)
        self.assertIn("add a final question mark", feedback)

    def test_question_retry_feedback_ignores_unrelated_errors(self):
        self.assertIsNone(_question_retry_feedback(
            sample(), ValueError("Title must be 8–80 characters")
        ))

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
        self.assertIsNone(_duplicate_retry_feedback(parsed, history, ValueError("Title invalid")))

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
        prompt = _build_prompt("brain_puzzle", [], 42, retry_feedback="Scene 3 narration must contain 12–18 words")
        self.assertIn("IMPORTANT CORRECTION FROM THE PREVIOUS ATTEMPT", prompt)
        self.assertIn("Scene 3 narration must contain 12–18 words", prompt)
        self.assertIn("recount every scene", prompt)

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
        with self.assertRaises(ValueError):
            validate_candidate(item)


    def test_batch_similarity_gate_catches_near_duplicate_candidates(self):
        first = {"premise": "A lighthouse keeper disappears before a storm. A young mechanic discovers the lamp sends coded warnings through its old gears.", "fingerprint": "one"}
        near_duplicate = {"premise": "Before a storm, the lighthouse keeper vanishes. A young mechanic finds that the lamp sends coded warnings using its ancient gears.", "fingerprint": "two"}
        unrelated = {"premise": "A botanist studies desert seeds that remain dormant for decades until rare rainfall triggers germination across the valley.", "fingerprint": "three"}
        duplicates = find_duplicate_premises([first, near_duplicate, unrelated], threshold=0.35)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["candidate_index"], 1)
        self.assertEqual(duplicates[0]["reason"], "premise_token_overlap")

    def test_duplicate_fingerprint_is_checked_even_when_prior_premise_is_missing(self):
        candidates = [{"premise": "A sufficiently long and distinctive premise about a lost observatory.", "fingerprint": "same"}]
        history = [{"premise": "", "fingerprint": "same"}]
        duplicates = find_duplicate_premises(candidates, history)
        self.assertEqual(duplicates[0]["reason"], "exact_fingerprint")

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
        self.assertEqual(duplicates[0]["reason"], "premise_token_overlap")

    def test_exact_fingerprint_is_checked_even_if_old_history_premise_is_missing(self):
        item = sample()
        history = [{"premise": "", "fingerprint": _fingerprint(item["premise"])}]
        history.extend({"premise": f"Unrelated historical premise number {index}."}
                       for index in range(120))
        with self.assertRaisesRegex(ValueError, "too similar"):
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
        history = [{"premise": item["premise"], "fingerprint": "old"}]
        with self.assertRaisesRegex(ValueError, "too similar"):
            validate_candidate(item, history)

    def test_single_and_parallel_workflows_do_not_require_source_packs(self):
        diagnostic = Path(".github/workflows/astra-single-lane-diagnostic.yml").read_text(
            encoding="utf-8"
        )
        batch = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(
            encoding="utf-8"
        )
        for workflow in (diagnostic, batch):
            self.assertNotIn("Collect independent factual evidence", workflow)
            self.assertNotIn("--sources-file", workflow)

    def test_every_sourced_factual_lane_has_a_collector_query(self):
        self.assertTrue(SOURCED_FACTUAL_LANES.issubset(LANES))
        self.assertTrue(SOURCED_FACTUAL_LANES.issubset(TOPIC_QUERIES))

    def test_candidate_schema_encourages_profile_minimum_scene_length(self):
        from astra_v2.github_local_story_generator import _candidate_json_schema
        compact = _candidate_json_schema("brain_puzzle")
        regular = _candidate_json_schema("mystery")
        self.assertEqual(
            compact["properties"]["performance_scenes"]["properties"]["challenge"]["properties"]["speech"]["minLength"],
            110,
        )
        self.assertEqual(
            regular["properties"]["performance_scenes"]["properties"]["hook"]["properties"]["speech"]["minLength"],
            68,
        )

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
        item["performance_scenes"][0]["speech"] = (
            "The lighthouse flashed twice, though its keeper was missing. 24 words. 24 words."
        )
        with self.assertRaisesRegex(ValueError, "Repeated word-count placeholder"):
            validate_candidate(item)

    def test_factual_source_pack_rejects_boilerplate_summaries(self):
        rows = [
            {"title": "Report A", "url": "https://a.example/one",
             "published": "2026-12-14", "publisher": "Publisher A",
             "summary": "Comprehensive up-to-date news coverage, aggregated from sources all over the world by Google News."},
            {"title": "Report B", "url": "https://b.example/two",
             "published": "2026-12-14", "publisher": "Publisher B",
             "summary": "Comprehensive up-to-date news coverage, aggregated from sources all over the world by Google News."},
        ]
        with self.assertRaisesRegex(ValueError, "at least two usable evidence items"):
            validate_source_pack(rows, "current_news")

    def test_entertainment_lanes_do_not_require_sources(self):
        prompt = _build_prompt("science_explained", [], 42)
        self.assertNotIn("Use ONLY the supplied source pack", prompt)
        self.assertIn("Use fresh names and a self-contained premise", prompt)

    def test_quick_quiz_is_required_to_use_a_validated_source_pack(self):
        rows = [
            {"title": "Quiz source A", "url": "https://a.example/quiz",
             "published": "2026-12-14", "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Quiz source B", "url": "https://b.example/quiz",
             "published": "2026-12-14", "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        self.assertEqual(len(validate_source_pack(rows, "quick_quiz")), 2)

    def test_current_news_rejects_stale_evidence(self):
        old = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        recent = datetime.now(timezone.utc).isoformat()
        rows = [
            {"title": "Recent report", "url": "https://a.example/recent",
             "published": recent, "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Old report", "url": "https://b.example/old",
             "published": old, "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        with self.assertRaisesRegex(ValueError, "within 72 hours"):
            validate_source_pack(rows, "current_news")

    def test_factual_source_pack_requires_two_distinct_publishers_and_metadata(self):
        rows = [
            {"title": "Research report A", "url": "https://a.example/report",
             "published": "2026-11-24T10:00:00+00:00", "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Research report B", "url": "https://b.example/report",
             "published": "2026-11-23T10:00:00+00:00", "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        validated = validate_source_pack(rows, "science_explained")
        self.assertEqual(len(validated), 2)
        self.assertGreater(len(validated[0]["summary"]), 100)

    def test_factual_source_pack_rejects_publisher_name_aliases_on_same_domain(self):
        rows = [
            {"title": "Report A", "url": "https://news.example/one",
             "published": "2026-12-14", "publisher": "Example News",
             "publisher_domain": "www.example.com",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Report B", "url": "https://news.example/two",
             "published": "2026-12-14", "publisher": "Example Media",
             "publisher_domain": "example.com",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        with self.assertRaisesRegex(ValueError, "distinct publishers"):
            validate_source_pack(rows, "india_gk")

    def test_factual_source_pack_rejects_same_publisher_twice(self):
        rows = [
            {"title": "Report A", "url": "https://a.example/one",
             "published": "2026-12-14", "publisher": "Same Publisher",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Report B", "url": "https://a.example/two",
             "published": "2026-12-14", "publisher": "Same Publisher",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        with self.assertRaisesRegex(ValueError, "distinct publishers"):
            validate_source_pack(rows, "india_gk")

    def test_factual_source_pack_rejects_missing_publication_metadata(self):
        rows = [
            {"title": "Report A", "url": "https://a.example/one",
             "published": "", "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Report B", "url": "https://b.example/two",
             "published": "2026-12-14", "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        with self.assertRaisesRegex(ValueError, "publication date"):
            validate_source_pack(rows, "psychology")

    def test_entertainment_prompt_does_not_require_evidence_pack(self):
        prompt = _build_prompt("science_explained", [], 42, [
            {"title": "Study A", "url": "https://a.example", "publisher": "Publisher A"},
            {"title": "Study B", "url": "https://b.example", "publisher": "Publisher B"},
        ])
        self.assertNotIn("Use ONLY the supplied source pack for factual claims", prompt)
        self.assertIn("Use fresh names and a self-contained premise", prompt)

    def test_supplied_sources_are_optional_in_entertainment_prompt(self):
        prompt = _build_prompt("science_explained", [], 42, [
            {"title": "Study A", "url": "https://a.example/study",
             "published": "2026-12-14", "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Study B", "url": "https://b.example/study",
             "published": "2026-12-14", "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ])
        self.assertNotIn("Use ONLY the supplied source pack for factual claims", prompt)
        self.assertIn("Use fresh names and a self-contained premise", prompt)

    def test_factual_source_pack_rejects_unparseable_publication_dates(self):
        rows = [
            {"title": "Report A", "url": "https://a.example/one",
             "published": "last Tuesday", "publisher": "Publisher A",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Report B", "url": "https://b.example/two",
             "published": "2026-12-14", "publisher": "Publisher B",
             "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        with self.assertRaisesRegex(ValueError, "publication date"):
            validate_source_pack(rows, "science_explained")

    def test_current_news_lane_is_explicitly_fictional(self):
        prompt = _build_prompt("current_news", [], 42, [
            {"title": "A verified headline", "url": "https://example.com/story"}
        ])
        self.assertIn("fictional breaking-news-style scenario", prompt)
        self.assertIn("never imply it is real news", prompt)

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

    def test_collector_fails_closed_when_only_headlines_are_available(self):
        rows = [
            {"title": "Headline one", "url": "https://example.com/one",
             "published": "2026-11-24T10:00:00+00:00", "publisher": "Publisher One",
             "summary": "Headline one"},
            {"title": "Headline two", "url": "https://another.example/two",
             "published": "2026-11-23T10:00:00+00:00", "publisher": "Publisher Two",
             "summary": "Headline two"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "sources.json"
            with patch("astra_v2.trend_source_collector._parse_feed", return_value=rows), \
                 patch("astra_v2.trend_source_collector._publisher_page_summary", return_value=""):
                with self.assertRaisesRegex(RuntimeError, "two substantive article summaries"):
                    collect("current_news", str(output))
            self.assertFalse(output.exists())

    def test_rejects_short_total_spoken_script(self):
        item = sample()
        for scene in item["performance_scenes"]:
            scene["speech"] = "It was dark outside."
        item["question"] = "What would you do if you found yourself trapped there alone?"
        with self.assertRaisesRegex(ValueError, "Complete spoken script must be 65–85 words"):
            validate_candidate(item)


if __name__ == "__main__":
    unittest.main()
