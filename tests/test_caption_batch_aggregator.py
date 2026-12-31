import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from astra_v2.caption_batch_aggregator import (
    REQUIRED_BATCH_LANES, aggregate_batch, validate_rendered_package, cross_lane_similarity_diagnostics,
    cross_lane_title_collision_diagnostics, editorial_evidence_diagnostics,
    claim_language_diagnostics, claim_source_overlap_diagnostics,
    source_alignment_manifest, accepted_unique_candidates, main, render_github_step_summary,
    merge_story_history_jsonl,
)
from astra_v2.github_local_story_generator import FACT_ROLES, ROLES, STRUCTURES, _fingerprint, _words


def write_package(root: Path, name: str, premise: str = (
    "A locked room door sometimes swings shut without anyone touching it. In a drafty building, "
    "air pressure and airflow can move a loose door toward its frame, making an ordinary event "
    "look like an unexplained locked-room mystery."
), content_type: str = "mystery", custom_lines: list[str] | None = None,
                  question_override: str | None = None,
                  research_sources: list[dict] | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    fingerprint = _fingerprint(premise)
    lines = [
        "A locked room door can sometimes swing shut even when nobody touches it.",
        "In a drafty building, pressure changes can move a loose door without a person nearby.",
        "A narrow gap beneath the door lets moving air push against its broad surface.",
        "When a hallway window opens, airflow can change direction and alter the pressure.",
        "The door may swing toward its frame and make the latch click into place.",
        "Checking the window and the door seal can reveal where the moving air enters.",
        "What looks like a locked-room mystery can have a simple explanation in ordinary airflow.",
    ]
    question = "What can make a locked-room door move when nobody touches it?"
    roles = STRUCTURES.get(content_type, ROLES)
    if content_type == "brain_puzzle":
        question = "How many sheep remain?"
        lines = [
            "A farmer has seventeen sheep. All but nine escape. How many remain?",
            "Pause. Think. Guess before the answer.",
            "The answer is: nine sheep remain.",
            "Because all but nine escape means nine did not escape, so nine remain.",
        ]
    if content_type == "psychology":
        lines = [
            "Have you noticed that you often favor evidence supporting what you already believe?",
            "Confirmation bias is the tendency to favor information that supports an existing belief.",
            "A traveler may remember reassuring reports and overlook warnings that challenge a preferred route.",
            "Checking evidence that disagrees with your first choice can improve everyday decisions.",
        ]
    if content_type == "what_if":
        lines = [
            "What if the observatory flashed once despite having no electricity?",
            "Imagine its caretaker vanished decades earlier, leaving the telescope locked.",
            "Suppose a student noticed flashes matched stars missing from tonight's sky.",
            "If she restored the warning system, the village would have time to prepare.",
        ]
    if custom_lines is not None:
        lines = custom_lines
    narration_lines = lines[:len(roles)]
    if question_override is not None:
        question = question_override
    candidate = {
        "content_id": "rayvan-" + fingerprint[:20],
        "content_type": content_type,
        "title": "Himalayas India" if content_type in {"india_gk", "geography_gk"} else "The Observatory Signal",
        "premise": premise,
        "premise_fingerprint": fingerprint,
        "question": question,
        "performance_scenes": [
            {"role": role, "speech": speech} for role, speech in zip(roles, narration_lines)
        ],
        "word_count": len(_words(" ".join(narration_lines + ([question] if question else [])))),
        "approved": False,
        "production_ready": False,
        "published": False,
    }
    if research_sources is not None:
        candidate["research_sources"] = research_sources
    candidate_path = folder / "candidate.json"
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
    (folder / "rayvan-short.mp4").write_bytes(b"0" * 2048)
    review = {
        "candidate_id": candidate["content_id"],
        "approved": False,
        "production_ready": False,
        "published": False,
        "render": {
            "output": f"output/{name}/rayvan-short.mp4",
            "duration_seconds": 33.0,
            "quality_check": "passed",
            "resolution": "1080x1920",
            "caption_count": 1,
            "published": False,
        },
    }
    (folder / "rayvan-short.review.json").write_text(json.dumps(review), encoding="utf-8")
    captions = {
        "schema_version": 1,
        "fps": 30,
        "duration_seconds": 33.0,
        "captions": [{"caption": " ".join(narration_lines), "start": 0.0, "end": 1.0}],
        "burned_in": True,
        "caption_coverage_complete": True,
        "captioned_words": len(" ".join(narration_lines).split()),
        "visual_asset_namespace": candidate["content_id"],
        "visual_asset_fingerprints": [_fingerprint(candidate["content_id"])],
        "visual_shots": [{"visual_index": 0}],
    }
    (folder / "rayvan-short.captions.json").write_text(json.dumps(captions), encoding="utf-8")
    return candidate_path


class CaptionBatchAggregatorTests(unittest.TestCase):
    def setUp(self):
        self.video_probe = patch(
            "astra_v2.caption_batch_aggregator.probe_video_duration", return_value=33.0
        )
        self.video_probe.start()

    def tearDown(self):
        self.video_probe.stop()

    def test_only_verified_mp4_packages_enter_history_even_on_partial_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch-output"
            valid = write_package(batch, "lane-one")
            broken = write_package(batch, "lane-two")
            (broken.parent / "rayvan-short.mp4").unlink()
            history = root / "history.jsonl"

            report = aggregate_batch(history, batch, 123, "failure")

            self.assertEqual(report["candidate_files_found"], 2)
            self.assertEqual(report["rendered_packages_verified"], 1)
            self.assertEqual(report["new_history_records"], 1)
            self.assertFalse(report["batch_complete"])
            self.assertFalse(report["history_merge_blocked"])
            self.assertEqual(len(report["rejected_packages"]), 1)
            self.assertTrue(history.exists())
            self.assertEqual(len(history.read_text(encoding="utf-8").splitlines()), 1)
            self.assertTrue((batch / "batch-report.json").is_file())

    def test_what_if_lane_package_needs_no_source_pack(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "science"
            folder.mkdir(parents=True)
            premise = (
                "A fictional thought experiment imagines a radio that reacts to human choices "
                "instead of predicting fixed events. Its warnings arrive as melodies, and a "
                "listener discovers the pattern changes whenever someone changes a decision during an imagined town-wide emergency."
            )
            fingerprint = _fingerprint(premise)
            lines = [
                "Imagine a radio that starts whispering tomorrow's weather before any forecast exists, but only when someone nearby is about to make a dangerous choice.",
                "If the radio's warnings arrived as a different melody each time, it might never explain what the danger would be.",
                "A listener could compare each melody with ordinary sounds around town and might discover a pattern pointing toward risky places.",
                "If someone changed a decision, the warning could change too, rather than predicting one fixed future.",
            ]
            question = "Would you trust the warning, or ignore a radio that cannot explain itself?"
            candidate = {
                "content_id": "rayvan-" + fingerprint[:20],
                "content_type": "what_if",
                "caption_duration_profile": "publisher_short_50_60_v1",
                "title": "The Radio That Heard Tomorrow",
                "premise": premise,
                "premise_fingerprint": fingerprint,
                "question": question,
                "performance_scenes": [
                    {"role": role, "speech": speech}
                    for role, speech in zip(STRUCTURES["what_if"], lines)
                ],
                "word_count": sum(len(line.split()) for line in lines) + len(question.split()),
                "approved": False,
                "production_ready": False,
                "published": False,
            }
            candidate_path = folder / "candidate.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            (folder / "rayvan-short.mp4").write_bytes(b"0" * 2048)
            review = {
                "candidate_id": candidate["content_id"],
                "approved": False,
                "production_ready": False,
                "published": False,
                "render": {
                    "output": "output/science/rayvan-short.mp4",
                    "duration_seconds": 53.0,
                    "caption_duration_profile": "publisher_short_50_60_v1",
                    "quality_check": "passed",
                    "resolution": "1080x1920",
                    "caption_count": 2,
                    "published": False,
                },
            }
            (folder / "rayvan-short.review.json").write_text(json.dumps(review), encoding="utf-8")
            captions = {
                "schema_version": 1,
                "fps": 30,
                "duration_seconds": 53.0,
                "caption_duration_profile": "publisher_short_50_60_v1",
                "captions": [{"caption": " ".join(lines[:2]), "start": 0.0, "end": 0.5}, {"caption": " ".join(lines[2:]), "start": 0.5, "end": 1.0}],
                "burned_in": True,
                "caption_coverage_complete": True,
                "captioned_words": len(" ".join(line for line in lines).split()),
                "visual_asset_namespace": candidate["content_id"],
                "visual_asset_fingerprints": [_fingerprint(candidate["content_id"])],
                "visual_shots": [{"visual_index": 0}],
            }
            (folder / "rayvan-short.captions.json").write_text(json.dumps(captions), encoding="utf-8")

            with patch("astra_v2.caption_batch_aggregator.probe_video_duration", return_value=53.0):
                validated, package = validate_rendered_package(candidate_path)

            self.assertEqual(validated["content_type"], "what_if")
            self.assertEqual(package["duration_seconds"], 53.0)
            self.assertNotIn("research_sources", validated)

    def test_rendered_package_rejects_unsolvable_brain_puzzle(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(
                Path(temp), "unsolvable-puzzle", content_type="brain_puzzle"
            )
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            candidate["performance_scenes"][0]["speech"] = (
                "In a dimly lit attic, a single unmarked brass weight in an old watchmaker's shop "
                "could change the fate of a struggling antique store by revealing a hidden mechanism."
            )
            candidate["performance_scenes"][2]["speech"] = (
                "The brass weight is a weight for balancing the antique store's scales."
            )
            candidate["performance_scenes"][3]["speech"] = (
                "Because the weight balances the scales, it could improve accurate inventory measurements."
            )
            candidate["word_count"] = (
                sum(len(scene["speech"].split()) for scene in candidate["performance_scenes"])
                + len(candidate["question"].split())
            )
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            narration = " ".join(scene["speech"] for scene in candidate["performance_scenes"])
            captions["captions"] = [{"caption": narration, "start": 0.0, "end": 1.0}]
            captions["captioned_words"] = len(narration.split())
            captions_path.write_text(json.dumps(captions), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "clear solvable question"):
                validate_rendered_package(candidate_path)

    def test_rendered_package_rejects_unverified_science_study_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(
                Path(temp), "unsupported-science", content_type="science_explained",
                custom_lines=[
                    "A mysterious signal is disappearing beneath the Bering Strait.",
                    "A recent study shows the signal is an underwater acoustic wave linked to geothermal activity.",
                    "The waves are caused by tectonic plates moving beneath the ocean.",
                    "This could affect communication systems around the world.",
                ],
            )
            with self.assertRaisesRegex(ValueError, "research-study findings and precise percentages"):
                validate_rendered_package(candidate_path)

    def test_rendered_package_rejects_invented_money_business_study_statistic(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(
                Path(temp), "unsupported-business-stat", content_type="money_business",
                custom_lines=[
                    "A study of 127 entrepreneurs found a surprising risk-management pattern.",
                    "Those who kept a separate risk wallet were 34% more likely to survive downturns.",
                    "The idea is to separate risk money from the cash needed for daily expenses.",
                    "That can help a business avoid selling long-term assets to cover immediate costs.",
                ],
            )
            with self.assertRaisesRegex(ValueError, "unsupported studies or precise percentages"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_visual_namespace_not_bound_to_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["visual_asset_namespace"] = "another-short"
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "namespace does not match"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_repeated_visual_asset_fingerprints(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["visual_asset_fingerprints"] = ["a" * 64, "a" * 64]
            captions["visual_shots"] = [{"visual_index": 0}, {"visual_index": 1}]
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unique SHA-256"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_tampered_premise_fingerprint(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            candidate["premise_fingerprint"] = "tampered"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fingerprint does not match"):
                validate_rendered_package(candidate_path)

    def test_review_package_requires_matching_candidate_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            review_path = candidate_path.with_name("rayvan-short.review.json")
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review["candidate_id"] = "different-candidate"
            review_path.write_text(json.dumps(review), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "candidate ID"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_invalid_caption_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["captions"][0]["start"] = 2.0
            captions["captions"][0]["end"] = 1.0
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "out-of-order timing"):
                validate_rendered_package(candidate_path)

    def test_aggregator_reports_lane_level_missing_and_rejected_reasons(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch"
            write_package(batch, "mystery", content_type="mystery")
            rejected_path = write_package(batch, "india_gk", content_type="india_gk")
            rejected_path.with_name("rayvan-short.mp4").unlink()
            report = aggregate_batch(root / "history.jsonl", batch, 901, "success")
            self.assertEqual(report["lane_diagnostics"]["mystery"]["status"], "verified")
            self.assertEqual(report["lane_diagnostics"]["mystery"]["reason"], "rendered_package_verified")
            self.assertEqual(report["lane_diagnostics"]["india_gk"]["status"], "package_rejected")
            self.assertIn("rendered MP4 is missing", report["lane_diagnostics"]["india_gk"]["rejected_packages"][0]["reason"])
            self.assertEqual(report["lane_diagnostics"]["brain_puzzle"]["status"], "no_candidate")
            self.assertEqual(report["lane_diagnostics"]["brain_puzzle"]["reason"], "no_candidate_file_in_batch_artifacts")
            self.assertEqual(len(report["lane_diagnostics"]), len(report["required_lanes"]))

    def test_github_step_summary_reports_all_lanes_and_sanitizes_untrusted_fields(self):
        report = {
            "run_id": "901",
            "batch_result": "success",
            "batch_complete": "false",
            "lane_diagnostics": {
                "brain_puzzle": {
                    "status": "verified",
                    "reason": "rendered_package_verified",
                    "candidate_files_found": 1,
                    "verified_packages": 1,
                    "rejected_packages": [],
                },
                "science_explained": {
                    "status": "package_rejected",
                    "reason": "candidate_package_failed_validation",
                    "candidate_files_found": 1,
                    "verified_packages": 0,
                    "rejected_packages": [{"reason": "missing video"}],
                },
                "india_gk": {
                    "status": ["|malicious|"],
                    "reason": "|inject|",
                    "candidate_files_found": "4",
                    "verified_packages": True,
                    "rejected_packages": "not-a-list",
                },
            },
        }
        summary = render_github_step_summary(report)
        for lane in REQUIRED_BATCH_LANES:
            self.assertIn(f"`{lane}`", summary)
        self.assertIn("`verified`", summary)
        self.assertIn("`package_rejected`", summary)
        self.assertIn("`unknown`", summary)
        self.assertIn("- Batch complete: `False`", summary)
        self.assertIn("`unavailable`", summary)
        self.assertNotIn("|malicious|", summary)
        self.assertNotIn("|inject|", summary)
        self.assertIn("does not publish to YouTube", summary)

    def test_cli_entrypoint_executes_aggregation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch"
            write_package(batch, "lane-one")
            history = root / "history.jsonl"
            main([
                "--history", str(history),
                "--batch-dir", str(batch),
                "--run-id", "456",
                "--batch-result", "success",
            ])
            report = json.loads((batch / "batch-report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["run_id"], "456")
            self.assertEqual(report["new_history_records"], 1)
            self.assertFalse(report["batch_complete"])
            self.assertFalse(report["history_merge_blocked"])
            self.assertTrue(history.exists())

    def test_review_package_rejects_wrong_portrait_resolution(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            review_path = candidate_path.with_name("rayvan-short.review.json")
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review["render"]["resolution"] = "1920x1080"
            review_path.write_text(json.dumps(review), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "1080x1920"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_caption_count_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            review_path = candidate_path.with_name("rayvan-short.review.json")
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review["render"]["caption_count"] = 2
            review_path.write_text(json.dumps(review), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "counts do not match"):
                validate_rendered_package(candidate_path)


    def test_review_package_rejects_incomplete_caption_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["caption_coverage_complete"] = False
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "complete burned-in caption coverage"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_caption_word_count_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["captioned_words"] -= 1
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "word count"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_missing_caption_word_even_when_count_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            words = captions["captions"][0]["caption"].split()
            words[0] = "Substituted"
            captions["captions"][0]["caption"] = " ".join(words)
            captions["captioned_words"] = sum(
                len(row["caption"].split()) for row in captions["captions"]
            )
            captions["caption_coverage_complete"] = True
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exactly cover"):
                validate_rendered_package(candidate_path)

    def test_ffmpeg_fallback_reads_duration_when_ffprobe_is_unavailable(self):
        self.video_probe.stop()
        from astra_v2.caption_batch_aggregator import probe_video_duration
        with patch("astra_v2.caption_batch_aggregator.shutil.which", side_effect=lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None), patch(
            "astra_v2.caption_batch_aggregator.subprocess.run",
            return_value=type("Result", (), {"stderr": "Duration: 00:01:02.50, start: 0.0", "stdout": ""})(),
        ):
            self.assertEqual(probe_video_duration(Path("sample.mp4")), 62.5)

    def test_review_package_rejects_actual_mp4_duration_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            with patch("astra_v2.caption_batch_aggregator.probe_video_duration", return_value=34.0):
                with self.assertRaisesRegex(ValueError, "actual MP4 and caption durations"):
                    validate_rendered_package(candidate_path)

    def test_review_package_rejects_duration_outside_selected_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            candidate["caption_duration_profile"] = "publisher_short_50_60_v1"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            review_path = candidate_path.with_name("rayvan-short.review.json")
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review["render"]["duration_seconds"] = 44.0
            review["render"]["caption_duration_profile"] = "publisher_short_50_60_v1"
            review_path.write_text(json.dumps(review), encoding="utf-8")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["duration_seconds"] = 44.0
            captions["caption_duration_profile"] = "publisher_short_50_60_v1"
            captions["captions"][0]["end"] = 44.0
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside selected profile"):
                validate_rendered_package(candidate_path)

    def test_review_package_rejects_caption_duration_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate_path = write_package(Path(temp), "lane-one")
            captions_path = candidate_path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["duration_seconds"] = 36.0
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "durations do not match"):
                validate_rendered_package(candidate_path)


    def test_aggregator_rejects_duplicate_title_against_prior_history(self):
        candidate = {
            "title": "The Silent Switch",
            "premise": "A different story about a storm lantern on a remote island.",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "A storm lantern shines on a remote island."},
            ],
        }
        accepted, duplicates = accepted_unique_candidates(
            [candidate],
            [{"title": "The Silent Switch", "premise": "An unmarked switch hides a business mechanism."}],
        )
        self.assertEqual(accepted, [])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["reason"], "duplicate_title")

    def test_partial_lane_runs_record_history_and_block_repeated_story(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            history = root / "history.jsonl"
            first_batch = root / "first-batch"
            second_batch = root / "second-batch"
            write_package(first_batch, "first-lane")
            first = aggregate_batch(history, first_batch, 100, "success")
            self.assertFalse(first["batch_complete"])
            self.assertEqual(first["new_history_records"], 1)
            self.assertFalse(first["history_merge_blocked"])

            write_package(second_batch, "second-lane")
            second = aggregate_batch(history, second_batch, 101, "success")
            self.assertFalse(second["batch_complete"])
            self.assertEqual(second["new_history_records"], 0)
            self.assertEqual(len(second["duplicate_candidates"]), 1)
            self.assertTrue(second["history_merge_blocked"])
            self.assertEqual(len(history.read_text(encoding="utf-8").splitlines()), 1)

    def test_aggregator_enriches_its_own_pending_generation_record(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch"
            candidate_path = write_package(batch, "first-lane")
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            scenes = candidate["performance_scenes"]
            story_text = " ".join([candidate["premise"], *[s["speech"] for s in scenes]])
            history = root / "history.jsonl"
            pending = {
                "title": candidate["title"],
                "premise": candidate["premise"],
                "fingerprint": candidate["premise_fingerprint"],
                "content_id": candidate["content_id"],
                "story_text": story_text,
                "status": "pending_render",
            }
            history.write_text(json.dumps(pending) + "\n", encoding="utf-8")

            report = aggregate_batch(history, batch, 100, "success")
            rows = [json.loads(line) for line in history.read_text().splitlines()]
            self.assertEqual(report["new_history_records"], 1)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["status"], "render_verified")
            captions = json.loads(
                candidate_path.with_name("rayvan-short.captions.json").read_text()
            )
            self.assertEqual(
                len(rows[0]["visual_asset_fingerprints"]),
                len(captions["visual_shots"]),
            )

    def test_complete_nine_lane_batch_rejects_reused_story_plots(self):
        required = (
            "brain_puzzle", "science_explained", "india_gk", "money_business",
            "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch"
            common_premise = (
                "The Himalayas form a high mountain arc along India's northern edge, "
                "shaping routes, weather, and river systems."
            )
            geography_source = [{
                "title": "The Himalayas and India's northern mountain arc",
                "summary": (
                    "The Himalayas form a high mountain arc along India's northern edge, "
                    "shaping routes, weather, and river systems. The Himalayas are a mountain "
                    "range in northern India."
                ),
                "url": "https://example.org/himalayas",
                "publisher": "Example Geography",
                "published": "2026-12-01T00:00:00+00:00",
                "publisher_domain": "example.org",
                "published": "2026-12-01T00:00:00+00:00",
            }]
            lane_content = {
                "brain_puzzle": {
                    "lines": [
                        "At a Himalayan weather station, 17 snow gauges were set out. All but 9 were buried. How many remained visible?",
                        "Pause. Think. Guess before the answer.",
                        "The answer is: nine gauges remained visible.",
                        "Because all but nine were buried, nine gauges remained visible.",
                    ],
                    "question": "How many gauges remained visible?",
                },
                "science_explained": {
                    "sources": [{
                        "title": "Himalayan snowmelt and river systems",
                        "summary": "The Himalayas form a high mountain arc along India's northern edge and shape regional routes and weather. Snow and glaciers store water that feeds major rivers. Mountain snow and glaciers release meltwater during warmer seasons. Seasonal melt can change the timing and amount of water entering downstream rivers, affecting floods, dry periods, and water supplies.",
                        "url": "https://example.org/himalayan-snowmelt",
                        "publisher": "Example Science",
                        "publisher_domain": "example.org",
                    }],
                    "lines": [
                        "The Himalayas rise along India's northern edge, where snow and ice store water that feeds major rivers.",
                        "Mountain snow and glaciers release meltwater that contributes to river flow during warmer seasons.",
                        "As temperatures rise, seasonal melt can change the timing and amount of water entering downstream rivers.",
                        "Understanding mountain water cycles helps communities plan for floods, dry periods, and changing water supplies.",
                    ],
                },
                "india_gk": {
                    "lines": [
                        "The Himalayas form a high mountain arc along India's northern edge.",
                        "Which mountain range is known for forming India's northern boundary? A) Himalayas B) Aravalli C) Western Ghats D) Satpura",
                        "The answer is A) The Himalayas.",
                        "The Himalayas form the northern mountain arc of India and shape regional climate and river systems.",
                    ],
                    "question": "Which mountain range is known for forming India's northern boundary?",
                    "sources": geography_source,
                },
                "money_business": {
                    "lines": [
                        "A mountain tour operator must choose between a larger fleet and safer weather buffers.",
                        "More vehicles could increase bookings, but extra departures would also raise fuel and maintenance costs.",
                        "A smaller schedule with weather buffers might protect customers and reduce cancellations, even if it limits daily sales.",
                        "The decision shows why reliability and risk control can matter as much as headline revenue.",
                    ],
                },
                "mystery": {
                    "lines": [
                        "A locked room door can sometimes swing shut even when nobody touches it.",
                        "In a drafty building, pressure changes can move a loose door without a person nearby.",
                        "A narrow gap beneath the door lets moving air push against its broad surface.",
                        "When a hallway window opens, airflow can change direction and alter the pressure.",
                        "The door may swing toward its frame and make the latch click into place.",
                        "Checking the window and the door seal can reveal where the moving air enters.",
                        "What looks like a locked-room mystery can have a simple explanation in ordinary airflow.",
                    ],
                },
                "geography_gk": {
                    "lines": [
                        "The Himalayas form a vast mountain arc along India's northern edge.",
                        "The Himalayas form a high mountain arc along India's northern edge and influence regional weather and river systems.",
                        "The Himalayas shape routes, weather, and rivers across the northern Indian subcontinent.",
                        "These mountain systems influence water, climate, and human settlement.",
                    ],
                    "question": "How do the Himalayas shape rivers and weather across northern India?",
                    "sources": [{
                        "title": "The Himalayas and India's northern mountain arc",
                        "summary": (
                            "The Himalayas form a vast mountain arc along India's northern edge. "
                            "The Himalayas form a high mountain arc along India's northern edge and influence "
                            "regional weather and river systems. The Himalayas shape routes, weather, and rivers "
                            "across the northern Indian subcontinent. Rivers originating in the Himalayas "
                            "support settlement and agriculture. The mountain arc influences water supply, "
                            "climate, and human settlement."
                        ),
                        "url": "https://example.org/himalayas-geography",
                        "publisher": "Example Geography",
                        "publisher_domain": "example.org",
                    }],
                },
                "psychology": {
                    "sources": [{
                        "title": "Confirmation bias in everyday decisions",
                        "summary": "The Himalayas form a high mountain arc along India's northern edge and shape routes, weather, and river systems. Confirmation bias is the tendency to favor information that supports an existing belief and discount information that challenges it. A traveler planning a Himalayan trip may remember reassuring route reports and overlook warnings. Seeking disconfirming evidence can improve decisions.",
                        "url": "https://example.org/confirmation-bias",
                        "publisher": "Example Psychology",
                        "publisher_domain": "example.org",
                    }],
                    "lines": [
                        "When you plan a Himalayan trip, do you notice evidence that supports the route you already prefer?",
                        "Confirmation bias is the tendency to favor information that fits an existing belief.",
                        "A traveler who expects one trail to be safest may remember reassuring reports and discount warnings that challenge that view.",
                        "Checking evidence that disagrees with your first choice can improve everyday decisions.",
                    ],
                },
                "what_if": {
                    "lines": [
                        "What if the Himalayas had no seasonal snow?",
                        "Imagine rivers downstream received less meltwater during warmer months.",
                        "Suppose farms and towns had to adjust storage and planting schedules.",
                        "If communities planned ahead, they could adapt, but water management would still be difficult.",
                    ],
                },
                "trending_topics": {
                    "sources": [{
                        "title": "Himalayan snow and glacier water supplies",
                        "summary": "The Himalayas form a high mountain arc along India's northern edge, shaping routes, weather, and river systems. Himalayan water systems are drawing attention from downstream communities. Changing snow and glacier patterns affect mountain water supplies and seasonal availability. The topic connects high-altitude environments with farming, energy, and city planning.",
                        "url": "https://example.org/himalayan-water",
                        "publisher": "Example Climate",
                        "publisher_domain": "example.org",
                    }],
                    "lines": [
                        "Why are Himalayan water systems drawing attention from communities downstream?",
                        "Changing snow and glacier patterns are part of wider discussions about mountain water supplies.",
                        "The topic connects high-altitude environments with farming, energy, and city planning.",
                        "The key question is how communities prepare for changing seasonal water availability.",
                    ],
                },
            }
            for lane in required:
                options = lane_content[lane]
                write_package(
                    batch, lane, premise=common_premise, content_type=lane,
                    custom_lines=options["lines"],
                    question_override=options.get("question"),
                    research_sources=options.get("sources"),
                )
            history = root / "history.jsonl"
            report = aggregate_batch(history, batch, 789, "success")
            self.assertTrue(
                report["batch_complete"],
                json.dumps({
                    "candidate_files_found": report["candidate_files_found"],
                    "verified_lanes": report["verified_lanes"],
                    "rejected_packages": report["rejected_packages"],
                    "missing_lanes": report["missing_lanes"],
                }, indent=2),
            )
            self.assertFalse(report["history_merge_blocked"])
            self.assertEqual(report["rendered_packages_verified"], 9)
            self.assertEqual(report["new_history_records"], 1)
            self.assertEqual(len(report["duplicate_candidates"]), 8)
            self.assertEqual(set(report["verified_lanes"]), set(required))
            self.assertEqual(len(history.read_text(encoding="utf-8").splitlines()), 1)


    def test_cross_lane_similarity_is_reported_as_advisory_only(self):
        candidates = [
            {
                "content_type": "science_explained",
                "content_id": "science-1",
                "title": "The Silent Observatory",
                "premise": "An abandoned observatory telescope tracks an approaching asteroid and warns a nearby village before impact.",
            },
            {
                "content_type": "what_if",
                "content_id": "whatif-1",
                "title": "The Telescope Warning",
                "premise": "An abandoned observatory telescope tracks an approaching asteroid and warns a nearby village before impact.",
            },
            {
                "content_type": "mystery",
                "content_id": "mystery-1",
                "title": "The Missing Recipe",
                "premise": "A baker discovers a handwritten recipe hidden beneath an old kitchen floor and solves a family mystery.",
            },
        ]

        findings = cross_lane_similarity_diagnostics(candidates)

        self.assertEqual(len(findings), 1)
        self.assertEqual(
            {findings[0]["lane_a"], findings[0]["lane_b"]},
            {"science_explained", "what_if"},
        )
        self.assertEqual(findings[0]["classification"], "advisory_cross_lane_overlap")
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])

    def test_cross_lane_similarity_ignores_same_lane_and_unrelated_topics(self):
        candidates = [
            {"content_type": "science_explained", "premise": "A telescope tracks an approaching asteroid near a village"},
            {"content_type": "science_explained", "premise": "A telescope tracks an approaching asteroid near a village"},
            {"content_type": "money_business", "premise": "A baker discovers a handwritten recipe beneath an old kitchen floor"},
        ]
        self.assertEqual(cross_lane_similarity_diagnostics(candidates), [])

    def test_editorial_evidence_diagnostics_flag_missing_sources_without_blocking(self):
        candidates = [
            {"content_type": "science_explained", "content_id": "science-1",
             "research_sources": []},
            {"content_type": "mystery", "content_id": "mystery-1",
             "research_sources": []},
            {"content_type": "psychology", "content_id": "psych-1",
             "research_sources": [{"title": "One source"}]},
        ]
        findings = editorial_evidence_diagnostics(candidates)
        self.assertEqual(len(findings), 2)
        missing = next(item for item in findings if item["lane"] == "science_explained")
        supplied = next(item for item in findings if item["lane"] == "psychology")
        self.assertEqual(missing["classification"], "missing_source_context")
        self.assertEqual(supplied["classification"], "source_context_unverified")
        for finding in findings:
            self.assertTrue(finding["human_fact_check_required"])
            self.assertFalse(finding["publication_blocked"])


    def test_claim_language_diagnostics_flag_research_and_numeric_claims_advisory(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "science-risk",
            "premise": "A 2023 study found a new effect.",
            "performance_scenes": [
                {"speech": "Researchers discovered it."},
                {"speech": "The project cost $975 million and the reported coordinates are 19.4326, -99.1332."},
            ],
        }, {
            "content_type": "mystery",
            "content_id": "fiction-ok",
            "premise": "A fictional detective follows a clue from 2023.",
            "performance_scenes": [{"speech": "The mystery is solved."}],
        }]
        findings = claim_language_diagnostics(candidates)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["candidate"], "science-risk")
        self.assertEqual(
            {flag["type"] for flag in findings[0]["flags"]},
            {"research_or_discovery_claim", "precise_financial_or_statistical_claim",
             "specific_year_or_date_claim", "coordinate_like_claim"},
        )
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])


    def test_financial_claim_diagnostics_cover_currency_formats_and_percentages(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "financial-format-variants",
            "premise": (
                "The estimates are $975 million, INR 12,500, Rs. 8 lakh, "
                "₹4.5 crore, £1,200, €2.4 million, ¥5,000, GBP 900, "
                "EUR 2, JPY 3,000, CNY 600, CAD 700, AUD 800, CHF 900, "
                "NZD 1,000, SGD 1,100, HKD 1,200, KRW 1,300, BRL 1,400, "
                "MXN 1,500, ZAR 1,600, AED 1,700, SAR 1,800, "
                "TRY 1,900, THB 2,000, IDR 2,100, PHP 2,200, MYR 2,300, "
                "SEK 2,400, NOK 2,500, DKK 2,600, PLN 2,700, RUB 2,800, "
                "TWD 2,900, PKR 3,000, BDT 3,100, LKR 3,200, NGN 3,300 "
                "and KES 3,400, while the rate changed by 18.5%, rose by 1,000%, and reached 12,500.5%. "
                "Malformed values 1,00%, 12,34,567%, 1,000.5,6%, and abc18.5% must not match."
            ),
            "performance_scenes": [],
        }]
        findings = claim_language_diagnostics(candidates)
        self.assertEqual(len(findings), 1)
        financial = next(
            flag for flag in findings[0]["flags"]
            if flag["type"] == "precise_financial_or_statistical_claim"
        )
        self.assertEqual(financial["match_count"], 42)
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])

    def test_coordinate_claim_diagnostics_cover_slash_and_signed_pairs(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "coordinate-variants",
            "premise": "The survey marker is at +19.4326 / -99.1332.",
            "performance_scenes": [
                {"speech": "A second marker is at 28.6139, 77.2090."},
            ],
        }]
        findings = claim_language_diagnostics(candidates)
        self.assertEqual(len(findings), 1)
        coordinate = next(
            flag for flag in findings[0]["flags"]
            if flag["type"] == "coordinate_like_claim"
        )
        self.assertEqual(coordinate["match_count"], 2)
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])


    def test_coordinate_claim_diagnostics_respect_geographic_boundaries(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "coordinate-boundaries",
            "premise": (
                "Boundary pairs are 90.0000, 180.0000 and "
                "-90.0000, -180.0000. Out-of-range pairs are "
                "91.0000, 181.0000 and -91.0000, -181.0000."
            ),
            "performance_scenes": [],
        }]
        findings = claim_language_diagnostics(candidates)
        self.assertEqual(len(findings), 1)
        coordinate = next(
            flag for flag in findings[0]["flags"]
            if flag["type"] == "coordinate_like_claim"
        )
        self.assertEqual(coordinate["match_count"], 2)
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])

    def test_coordinate_claim_diagnostics_ignore_out_of_range_and_low_precision_pairs(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "not-coordinate-pairs",
            "premise": (
                "These values are not valid coordinate pairs: "
                "91.0000, 45.0000; 45.0000, 181.0000; "
                "19.43, 99.13."
            ),
            "performance_scenes": [],
        }]
        self.assertEqual(claim_language_diagnostics(candidates), [])

    def test_claim_source_overlap_diagnostics_are_retrieval_only_and_advisory(self):
        candidates = [{
            "content_type": "science_explained",
            "content_id": "science-source-review",
            "premise": "Researchers discovered ancient water beneath Mars in 2024.",
            "performance_scenes": [{
                "speech": "The company transferred $975 million through hidden accounts."
            }],
            "research_sources": [
                {
                    "title": "Researchers find evidence of ancient water on Mars",
                    "summary": "Scientists report ancient water deposits beneath the Mars surface.",
                    "url": "https://example.org/mars-water",
                    "publisher": "Example Science",
                    "published": "2026-12-01",
                },
                {
                    "title": "Local football club wins regional cup",
                    "summary": "The final match ended after extra time.",
                    "url": "https://example.org/football",
                    "publisher": "Example Sport",
                },
            ],
        }, {
            "content_type": "mystery",
            "content_id": "fiction-source-review",
            "premise": "A fictional detective follows a hidden clue through an empty station.",
            "performance_scenes": [],
            "research_sources": [],
        }]

        findings = claim_source_overlap_diagnostics(candidates)

        self.assertEqual(len(findings), 2)
        mars = next(item for item in findings if item["claim_location"] == "premise")
        finance = next(item for item in findings if item["claim_location"] == "scene_1")
        self.assertEqual(mars["candidate"], "science-source-review")
        self.assertEqual(mars["source_candidates"][0]["url"], "https://example.org/mars-water")
        self.assertEqual(
            mars["source_candidates"][0]["match_classification"],
            "possible_lexical_overlap_for_review",
        )
        self.assertFalse(mars["source_candidates"][0]["verified_support"])
        self.assertEqual(
            finance["source_candidates"][0]["match_classification"],
            "weak_or_no_lexical_overlap",
        )
        self.assertFalse(mars["publication_blocked"])
        self.assertFalse(finance["publication_blocked"])
        for finding in findings:
            self.assertTrue(finding["human_review_required"])
            self.assertFalse(finding["automated_verification"])

    def test_source_alignment_manifest_blocks_unrelated_vending_machine_claims(self):
        candidate = {
            "content_type": "psychology",
            "content_id": "vending-machine-psychology",
            "premise": "Imagine a world where an unmarked button on a vending machine changes a person's access to essential supplies.",
            "question": "Why can a small design choice change behaviour?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Have you ever noticed a small button on a vending machine?"},
                {"role": "surprising_fact", "speech": "A study found that the placement of an unmarked button on a vending machine can influence people's snack choices."},
                {"role": "explanation", "speech": "Researchers discovered that subtle design changes alter perceived value and encourage repeated purchases."},
            ],
            "research_sources": [
                {
                    "title": "A reporting checklist for behavioural science research",
                    "summary": "This article discusses transparent reporting practices for behavioural science and language model research, including reproducibility, research methods, and publication standards.",
                    "url": "https://nature.example/research-checklist",
                    "publisher": "Nature Example",
                    "publisher_domain": "nature.example",
                },
                {
                    "title": "How research spending affects productivity",
                    "summary": "This report examines research budgets, business productivity, economic investment, and changes in corporate spending across industries.",
                    "url": "https://forbes.example/research-spending",
                    "publisher": "Forbes Example",
                    "publisher_domain": "forbes.example",
                },
            ],
        }
        manifest = source_alignment_manifest(candidate)
        self.assertEqual(manifest["status"], "candidate_source_alignment_missing")
        self.assertFalse(manifest["all_factual_claims_have_candidate_source"])
        self.assertEqual(manifest["factual_claim_count"], 2)
        self.assertFalse(manifest["automated_verification"])
        self.assertTrue(manifest["human_review_required"])

    def test_rendered_factual_lane_does_not_require_source_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_package(Path(directory), "psychology", content_type="psychology")
            candidate, _ = validate_rendered_package(path)
            self.assertEqual(candidate["content_type"], "psychology")

    def test_rendered_creative_lane_does_not_require_factual_source_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_package(Path(directory), "mystery", content_type="mystery")
            candidate, _ = validate_rendered_package(path)
            self.assertEqual(candidate["content_type"], "mystery")

    def test_rendered_geography_package_rejects_unrelated_publisher_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_package(Path(directory), "arctic", content_type="geography_gk")
            candidate = json.loads(path.read_text(encoding="utf-8"))
            premise = "A remote, unmarked ice shelf in the Arctic Ocean has become a flashpoint for geopolitical tension between two nations."
            question = "Why is this seemingly insignificant ice shelf causing such intense international conflict?"
            lines = [
                "You have probably heard of the Antarctic Treaty, but what about the Arctic?",
                "A small, unmarked ice shelf in the Arctic Ocean is sparking a fierce dispute between two nations over territorial claims and resource rights.",
                "This ice shelf, located near the northernmost tip of Greenland, has become a flashpoint because both Denmark and Canada are claiming it as part of their respective territories.",
                "The dispute highlights implications for international relations, resource management, and climate change policies.",
            ]
            fingerprint = _fingerprint(premise)
            candidate.update({
                "title": "The Arctic Divide",
                "premise": premise,
                "premise_fingerprint": fingerprint,
                "content_id": "rayvan-" + fingerprint[:20],
                "question": question,
                "performance_scenes": [
                    {"role": role, "speech": speech}
                    for role, speech in zip(STRUCTURES["geography_gk"], lines)
                ],
                "word_count": sum(len(line.split()) for line in lines) + len(question.split()),
                "research_sources": [
                    {
                        "title": "How Much of Earth's Surface Do Oceans Cover?",
                        "url": "https://www.jagranjosh.com/general-knowledge/how-much-earth-does-ocean-cover-1820007319-1",
                        "published": "2026-03-26T03:59:00+00:00",
                        "publisher": "Jagran Josh",
                        "publisher_domain": "jagranjosh.com",
                        "summary": "Earth is called the Blue Planet because abundant water is visible from space. This water is primarily in the form of oceans.",
                    },
                    {
                        "title": "Inside Earth's Most Complicated Ocean Border",
                        "url": "https://www.msn.com/en-au/news/other/inside-earth-s-most-complicated-ocean-border/vi-AA2hvr0U",
                        "published": "2026-11-15T16:00:00+00:00",
                        "publisher": "MSN",
                        "publisher_domain": "msn.com",
                        "summary": "Explore the geography and geopolitical complexities of one of the world's most complicated ocean borders. Iran hits eight oil tankers.",
                    },
                ],
            })
            path.write_text(json.dumps(candidate), encoding="utf-8")
            review_path = path.with_name("rayvan-short.review.json")
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review["candidate_id"] = candidate["content_id"]
            review_path.write_text(json.dumps(review), encoding="utf-8")
            captions_path = path.with_name("rayvan-short.captions.json")
            captions = json.loads(captions_path.read_text(encoding="utf-8"))
            captions["visual_asset_namespace"] = candidate["content_id"]
            captions["captions"][0]["caption"] = " ".join(lines)
            captions["captioned_words"] = len(" ".join(lines).split())
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            candidate, _ = validate_rendered_package(path)
            self.assertEqual(candidate["content_type"], "geography_gk")

    def test_source_alignment_manifest_accepts_relevant_summary_for_human_review(self):
        candidate = {
            "content_type": "psychology",
            "content_id": "zeigarnik-effect",
            "premise": "The Zeigarnik effect describes how unfinished tasks remain more memorable than completed tasks.",
            "question": "Why can unfinished tasks remain in memory?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Have you ever left a task unfinished?"},
                {"role": "surprising_fact", "speech": "The Zeigarnik effect describes why unfinished tasks remain more memorable than completed tasks."},
                {"role": "explanation", "speech": "Research on the Zeigarnik effect connects incomplete tasks with stronger recall than completed tasks."},
            ],
            "research_sources": [{
                "title": "Zeigarnik effect and memory research",
                "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
                "url": "https://example.org/zeigarnik",
                "publisher": "Example Research Publisher",
                "publisher_domain": "example.org",
            }],
        }
        manifest = source_alignment_manifest(candidate)
        self.assertTrue(manifest["all_factual_claims_have_candidate_source"])
        self.assertEqual(manifest["factual_claim_count"], 3)
        self.assertFalse(manifest["automated_verification"])

    def test_cross_lane_exact_title_collision_is_reported_as_advisory(self):
        candidates = [
            {"content_type": "psychology", "content_id": "psych-1", "title": "The Missing Signal"},
            {"content_type": "what_if", "content_id": "whatif-1", "title": "  the   missing signal  "},
            {"content_type": "mystery", "content_id": "mystery-1", "title": "The Lost Key"},
        ]
        findings = cross_lane_title_collision_diagnostics(candidates)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["title"], "The Missing Signal")
        self.assertEqual(
            {item["lane"] for item in findings[0]["matches"]},
            {"psychology", "what_if"},
        )
        self.assertEqual(findings[0]["classification"], "advisory_cross_lane_title_collision")
        self.assertTrue(findings[0]["human_review_recommended"])
        self.assertFalse(findings[0]["publication_blocked"])

    def test_cross_lane_title_collision_ignores_same_lane_reuse(self):
        candidates = [
            {"content_type": "mystery", "content_id": "m1", "title": "The Lost Key"},
            {"content_type": "mystery", "content_id": "m2", "title": "The Lost Key"},
        ]
        self.assertEqual(cross_lane_title_collision_diagnostics(candidates), [])

    def test_cross_lane_similarity_threshold_must_be_valid(self):
        with self.assertRaisesRegex(ValueError, "threshold"):
            cross_lane_similarity_diagnostics([], threshold=0)


    def test_weak_lexical_source_alignment_is_advisory_not_a_block(self):
        candidate = {
            "content_type": "psychology",
            "content_id": "habit-example",
            "premise": "Why do shoppers often return to familiar products?",
            "question": "What makes familiar choices feel easier?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Have you ever picked the same cereal again?"},
                {"role": "surprising_fact", "speech": "Familiar routines can influence everyday choices."},
                {"role": "explanation", "speech": "Habit and prior experience may shape what feels convenient."},
            ],
            "research_sources": [{
                "title": "Consumer decision-making and routine",
                "summary": "A broad review of consumer decisions, convenience, and everyday purchasing patterns.",
                "url": "https://example.org/consumer-decisions",
                "publisher": "Example Research Publisher",
                "publisher_domain": "example.org",
            }],
        }
        manifest = source_alignment_manifest(candidate)
        self.assertFalse(manifest["all_factual_claims_have_candidate_source"])
        self.assertTrue(manifest["human_review_required"])
        self.assertFalse(manifest["automated_verification"])
        self.assertTrue(all(
            claim["classification"] == "human_source_review_required"
            for claim in manifest["claims"]
        ))


    def test_deterministic_history_merge_preserves_concurrent_additions(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_jsonl

        first_premise = "A lighthouse keeper records unusual tides."
        second_premise = "A student maps a hidden underground river."
        first = {"title": "Lighthouse Tides", "premise": first_premise,
                 "fingerprint": _fingerprint(first_premise)}
        second = {"title": "Hidden River", "premise": second_premise,
                  "fingerprint": _fingerprint(second_premise)}
        remote = json.dumps(first) + "\n"
        proposed = json.dumps(first) + "\n" + json.dumps(second) + "\n"

        merged = merge_story_history_jsonl(remote, proposed)
        rows = [json.loads(line) for line in merged.splitlines()]

        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {row["fingerprint"] for row in rows},
            {first["fingerprint"], second["fingerprint"]},
        )
        self.assertEqual(
            merged,
            merge_story_history_jsonl(proposed, remote),
            "union output must not depend on input order",
        )

    def test_duplicate_history_hashes_upgrade_status_and_union_visual_assets(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_jsonl

        premise = "A lighthouse keeper records unusual tides."
        fingerprint = _fingerprint(premise)
        pending = {
            "title": "Lighthouse Tides", "premise": premise,
            "fingerprint": fingerprint, "content_id": "rayvan-" + fingerprint[:20],
            "status": "pending_render", "visual_asset_fingerprints": ["b" * 64],
        }
        verified = {
            "title": "Lighthouse Tides", "premise": premise,
            "fingerprint": fingerprint, "content_id": "rayvan-" + fingerprint[:20],
            "status": "render_verified", "visual_asset_fingerprints": ["a" * 64],
        }

        merged = merge_story_history_jsonl(
            json.dumps(pending) + "\n", json.dumps(verified) + "\n"
        )
        rows = [json.loads(line) for line in merged.splitlines()]

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "render_verified")
        self.assertEqual(rows[0]["visual_asset_fingerprints"], ["a" * 64, "b" * 64])

    def test_history_merge_rejects_malformed_or_unidentifiable_records(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_jsonl

        malformed = (
            "{not-json}\n",
            json.dumps(["not", "an", "object"]) + "\n",
            json.dumps({"title": "Missing premise"}) + "\n",
            json.dumps({"title": "Bad hash", "premise": "A story", "fingerprint": "bad"}) + "\n",
            json.dumps({"title": "Mismatched hash", "premise": "A story", "fingerprint": "a" * 64}) + "\n",
        )
        for content in malformed:
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    merge_story_history_jsonl("", content)

    def test_history_merge_fails_closed_on_conflicting_duplicate_fields(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_jsonl

        premise = "A lighthouse keeper records unusual tides."
        fingerprint = _fingerprint(premise)
        left = {"title": "Lighthouse Tides", "premise": premise,
                "fingerprint": fingerprint, "content_id": "rayvan-" + fingerprint[:20]}
        right = {**left, "content_id": "different-content-id"}
        with self.assertRaisesRegex(ValueError, "conflicting history field"):
            merge_story_history_jsonl(json.dumps(left), json.dumps(right))

    def test_retry_merge_after_remote_update_preserves_both_writers(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_jsonl

        rows = []
        for title, premise in (
            ("Base", "The base story about a lighthouse."),
            ("Batch", "The batch story about a mountain observatory."),
            ("Publisher", "The publisher story about a river crossing."),
        ):
            rows.append({"title": title, "premise": premise, "fingerprint": _fingerprint(premise)})
        base = json.dumps(rows[0]) + "\n"
        proposed = merge_story_history_jsonl(base, base + json.dumps(rows[1]) + "\n")
        # Simulate a competing publisher commit arriving before the batch push.
        updated_remote = base + json.dumps(rows[2]) + "\n"

        retried = merge_story_history_jsonl(updated_remote, proposed)
        fingerprints = {json.loads(line)["fingerprint"] for line in retried.splitlines()}

        self.assertEqual(fingerprints, {row["fingerprint"] for row in rows})

    def test_competing_publisher_and_batch_git_pushes_both_survive_retry(self):
        from astra_v2.caption_batch_aggregator import merge_story_history_files

        def git(cwd, *args, check=True):
            return subprocess.run(
                ["git", *args], cwd=cwd, check=check,
                capture_output=True, text=True,
            )

        def commit_identity(cwd):
            git(cwd, "config", "user.name", "ASTRA test")
            git(cwd, "config", "user.email", "astra-test@example.invalid")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            remote = root / "remote.git"
            initial = root / "initial"
            batch = root / "batch"
            publisher = root / "publisher"
            git(root, "init", "--bare", str(remote))
            git(root, "clone", str(remote), str(initial))
            commit_identity(initial)
            git(initial, "checkout", "-b", "main")

            def record(title, premise):
                return {
                    "title": title, "premise": premise,
                    "fingerprint": _fingerprint(premise),
                }

            base = record("Base", "The base story about a lighthouse.")
            batch_record = record("Batch", "The batch story about a mountain observatory.")
            publisher_record = record("Publisher", "The publisher story about a river crossing.")
            history = initial / "data" / "story_history.jsonl"
            history.parent.mkdir(parents=True)
            history.write_text(json.dumps(base) + "\n", encoding="utf-8")
            git(initial, "add", "data/story_history.jsonl")
            git(initial, "commit", "-m", "Initialize story history")
            git(initial, "push", "-u", "origin", "main")
            git(root, "--git-dir", str(remote), "symbolic-ref", "HEAD", "refs/heads/main")

            git(root, "clone", str(remote), str(batch))
            git(root, "clone", str(remote), str(publisher))
            commit_identity(batch)
            commit_identity(publisher)

            batch_history = batch / "data" / "story_history.jsonl"
            batch_history.write_text(
                json.dumps(base) + "\n" + json.dumps(batch_record) + "\n",
                encoding="utf-8",
            )
            git(batch, "add", "data/story_history.jsonl")
            git(batch, "commit", "-m", "Caption batch appends story")

            publisher_history = publisher / "data" / "story_history.jsonl"
            publisher_history.write_text(
                json.dumps(base) + "\n" + json.dumps(publisher_record) + "\n",
                encoding="utf-8",
            )
            git(publisher, "add", "data/story_history.jsonl")
            git(publisher, "commit", "-m", "Publisher appends story")
            git(publisher, "push", "origin", "HEAD:main")

            proposed = root / "batch-proposal.jsonl"
            proposed.write_text(batch_history.read_text(encoding="utf-8"), encoding="utf-8")
            stale_push = git(batch, "push", "origin", "HEAD:main", check=False)
            self.assertNotEqual(stale_push.returncode, 0, "stale batch push must be rejected")

            git(batch, "fetch", "origin", "main")
            git(batch, "reset", "--hard", "origin/main")
            remote_snapshot = root / "remote-history.jsonl"
            remote_snapshot.write_text(
                git(batch, "show", "origin/main:data/story_history.jsonl").stdout,
                encoding="utf-8",
            )
            merge_story_history_files(
                remote_snapshot, proposed, batch / "data" / "story_history.jsonl"
            )
            git(batch, "add", "data/story_history.jsonl")
            git(batch, "commit", "-m", "Retry merged ASTRA story history")
            git(batch, "push", "origin", "HEAD:main")

            durable = git(root, "--git-dir", str(remote), "show", "main:data/story_history.jsonl").stdout
            durable_fingerprints = {
                json.loads(line)["fingerprint"] for line in durable.splitlines()
            }
            self.assertEqual(
                durable_fingerprints,
                {base["fingerprint"], batch_record["fingerprint"], publisher_record["fingerprint"]},
            )

    def test_invalid_history_still_produces_lane_report_and_blocks_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch = root / "batch"
            write_package(batch, "lane-one")
            history = root / "history.jsonl"
            malformed_history = "{not-json}\n"
            history.write_text(malformed_history, encoding="utf-8")

            report = aggregate_batch(history, batch, 808, "success")

            self.assertEqual(report["rendered_packages_verified"], 1)
            self.assertEqual(report["lane_render_status"], "partial_or_failed")
            self.assertFalse(report["history_comparison_available"])
            self.assertEqual(report["history_persistence_status"], "blocked_invalid_history")
            self.assertTrue(report["history_merge_blocked"])
            self.assertTrue(report["history_persistence_error"])
            self.assertEqual(history.read_text(encoding="utf-8"), malformed_history)
            self.assertTrue((batch / "batch-report.json").is_file())


if __name__ == "__main__":
    unittest.main()