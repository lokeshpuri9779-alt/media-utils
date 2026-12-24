import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.validate_caption_candidate import validate_candidate_file


class CaptionCandidateRenderGateTests(unittest.TestCase):
    def write_candidate(self, candidate):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "candidate.json"
        path.write_text(json.dumps(candidate), encoding="utf-8")
        return path

    def test_rejects_weight_puzzle_with_no_deductive_clues_or_question(self):
        candidate = {
            "content_type": "brain_puzzle",
            "content_id": "fixture-weight-watch",
            "performance_scenes": [
                {
                    "role": "challenge",
                    "speech": (
                        "In a dimly lit attic, a single, unmarked brass weight found "
                        "in an old watchmaker's shop could change the fate of a struggling "
                        "antique store by revealing a hidden mechanism for optimizing inventory "
                        "and customer engagement."
                    ),
                },
                {"role": "thinking_pause", "speech": "Pause. Think. Guess. Or solve it."},
                {"role": "answer", "speech": "The brass weight is a weight for balancing the antique store's scales."},
                {
                    "role": "explanation",
                    "speech": (
                        "The weight's purpose aligns with the store's need to optimize inventory. "
                        "Balancing scales ensures accurate measurements because it improves trust."
                    ),
                },
            ],
        }
        path = self.write_candidate(candidate)
        with self.assertRaisesRegex(ValueError, "clear solvable question"):
            validate_candidate_file(path, "brain_puzzle")

    def test_accepts_self_contained_wording_puzzle(self):
        candidate = {
            "content_type": "brain_puzzle",
            "content_id": "fixture-sheep",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has 17 sheep. All but 9 escape. How many sheep remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "The answer is nine sheep."},
                {"role": "explanation", "speech": "Because all but nine means nine sheep stayed behind."},
            ],
        }
        path = self.write_candidate(candidate)
        self.assertEqual(
            validate_candidate_file(path, "brain_puzzle")["content_id"],
            "fixture-sheep",
        )

    def test_cli_imports_repository_package_when_run_outside_repo_root(self):
        candidate = {
            "content_type": "brain_puzzle",
            "content_id": "fixture-sheep-cli",
            "performance_scenes": [
                {"role": "challenge", "speech": "A farmer has 17 sheep. All but 9 escape. How many sheep remain?"},
                {"role": "thinking_pause", "speech": "Pause and think before you answer."},
                {"role": "answer", "speech": "The answer is nine sheep."},
                {"role": "explanation", "speech": "Because all but nine means nine sheep stayed behind."},
            ],
        }
        path = self.write_candidate(candidate)
        script = Path(__file__).resolve().parents[1] / "scripts" / "validate_caption_candidate.py"
        with tempfile.TemporaryDirectory() as working_directory:
            result = subprocess.run(
                [sys.executable, str(script), "--candidate", str(path), "--lane", "brain_puzzle"],
                cwd=working_directory,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ASTRA_RENDER_EDITORIAL_GATE=passed", result.stdout)

    def test_rejects_geography_claims_without_topic_matched_sources(self):
        candidate = {
            "content_type": "geography_gk",
            "content_id": "fixture-arctic-ice-shelf",
            "title": "The Arctic Divide",
            "premise": "A remote, unmarked ice shelf in the Arctic Ocean has become a flashpoint for geopolitical tension between two nations.",
            "question": "Why is this seemingly insignificant ice shelf causing such intense international conflict?",
            "research_sources": [
                {"title": "How Much of Earth's Surface Do Oceans Cover?", "summary": "Earth is called the Blue Planet because abundant water covers its surface."},
                {"title": "Inside Earth's most complicated ocean border", "summary": "Explore the geography and geopolitical complexities of one of the world's most complicated ocean borders."},
                {"title": "Earth's orbital wobble triggered rapid climate chaos during the dinosaur age", "summary": "New research suggests Earth's climate can swing wildly on short timescales during hot greenhouse periods."},
            ],
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "You've probably heard of the Antarctic Treaty, but what about the Arctic?"},
                {"role": "surprising_fact", "speech": "A small, unmarked ice shelf in the Arctic Ocean is sparking a fierce dispute between two nations over territorial claims and resource rights."},
                {"role": "explanation", "speech": "This ice shelf, located near the northernmost tip of Greenland, has become a flashpoint because both Denmark and Canada are claiming it as part of their respective territories, despite its remote location and lack of clear boundaries."},
                {"role": "why_it_matters", "speech": "The dispute highlights how small geographic features can have major implications for international relations and resource management."},
            ],
        }
        path = self.write_candidate(candidate)
        with self.assertRaisesRegex(ValueError, "geography_gk source alignment missing"):
            validate_candidate_file(path, "geography_gk")

    def test_rejects_geography_claims_without_named_place_source(self):
        candidate = {
            "content_type": "geography_gk",
            "content_id": "fixture-geography-source",
            "title": "The Arctic Divide",
            "premise": "A remote ice shelf in the Arctic Ocean is a flashpoint between Denmark and Canada.",
            "question": "Why is this ice shelf causing international conflict?",
            "research_sources": [{
                "title": "How Much of Earth's Surface Do Oceans Cover?",
                "url": "https://publisher.example/ocean-coverage",
                "published": "2026-12-01T00:00:00+00:00",
                "publisher": "Publisher Example",
                "publisher_domain": "publisher.example",
                "summary": "Earth is a blue planet because abundant water covers most of its observable surface.",
            }],
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "You have heard of the Antarctic Treaty, but what about the Arctic?"},
                {"role": "surprising_fact", "speech": "A small ice shelf in the Arctic Ocean is sparking a dispute between Denmark and Canada."},
                {"role": "explanation", "speech": "The shelf is near Greenland, and Denmark and Canada claim it as part of their territories."},
                {"role": "why_it_matters", "speech": "The dispute affects international relations and resource rights."},
            ],
        }
        path = self.write_candidate(candidate)
        with self.assertRaisesRegex(ValueError, "no supplied publisher source supports the named place and claim"):
            validate_candidate_file(path, "geography_gk")

    def test_rejects_india_gk_without_answer_aligned_publisher_source(self):
        candidate = {
            "content_type": "india_gk",
            "content_id": "fixture-india-gk-source",
            "premise": "The Himalayas form the northern mountain arc of India.",
            "question": "Which mountain range is known for forming India's northern boundary?",
            "research_sources": [{
                "title": "India Constitution Day history and significance",
                "url": "https://publisher.example/constitution-day",
                "published": "2026-12-01T00:00:00+00:00",
                "publisher": "Publisher Example",
                "publisher_domain": "publisher.example",
                "summary": "Constitution Day marks the adoption of India's Constitution in 1949 by the Constituent Assembly.",
            }],
            "performance_scenes": [
                {"role": "quiz_hook", "speech": "The Himalayas form the northern mountain arc of India."},
                {"role": "question_or_options", "speech": "Which mountain range is known for forming India's northern boundary? A) Himalayas B) Aravalli C) Western Ghats D) Satpura"},
                {"role": "answer_reveal", "speech": "The answer is A) The Himalayas."},
                {"role": "explanation", "speech": "The Himalayas form the northern mountain arc of the Indian subcontinent."},
            ],
        }
        path = self.write_candidate(candidate)
        with self.assertRaisesRegex(ValueError, "no supplied publisher source names the answer entity"):
            validate_candidate_file(path, "india_gk")

    def test_rejects_candidate_from_a_different_lane(self):
        candidate = {
            "content_type": "mystery",
            "performance_scenes": [],
        }
        path = self.write_candidate(candidate)
        with self.assertRaisesRegex(ValueError, "lane mismatch"):
            validate_candidate_file(path, "brain_puzzle")

    def test_workflow_revalidates_after_generation_and_before_render(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        generated = workflow.index("python -m astra_v2.github_local_story_generator")
        gate = workflow.index("python scripts/validate_caption_candidate.py")
        rendered = workflow.index("python -m astra_v2.caption_short_pipeline")
        self.assertLess(generated, gate)
        self.assertLess(gate, rendered)
        self.assertIn('--lane "${{ matrix.lane }}"', workflow)


if __name__ == "__main__":
    unittest.main()
