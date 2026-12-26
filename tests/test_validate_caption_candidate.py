import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import validate_caption_candidate


class ValidateCaptionCandidateTests(unittest.TestCase):
    def test_psychology_lexical_mismatch_reaches_human_review(self):
        candidate = {
            "content_type": "psychology",
            "content_id": "psychology-cereal-choice",
            "research_sources": [{
                "title": "Anchoring in consumer decisions",
                "summary": "A publisher summary with substantive context about consumer decisions.",
                "publisher": "Example Publisher",
                "publisher_domain": "example.org",
                "url": "https://example.org/consumer-decisions",
            }],
        }
        manifest = {
            "human_review_required": True,
            "all_factual_claims_have_candidate_source": False,
        }

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.json"
            path.write_text(json.dumps(candidate), encoding="utf-8")
            with (
                patch.object(validate_caption_candidate, "validate_lane_content"),
                patch.object(validate_caption_candidate, "source_alignment_manifest", return_value=manifest),
                patch.object(validate_caption_candidate, "validate_source_pack", return_value=candidate["research_sources"]) as source_pack,
            ):
                result = validate_caption_candidate.validate_candidate_file(path, "psychology")

        self.assertEqual(result, candidate)
        source_pack.assert_called_once_with(candidate["research_sources"], "psychology")


if __name__ == "__main__":
    unittest.main()
