import os
import unittest
from unittest.mock import patch

from astra_v2.independent_editorial_reviewer import assess


class EditorialReviewerTests(unittest.TestCase):
    def setUp(self):
        self.free_tier = patch.dict(os.environ, {"ASTRA_GEMINI_FREE_CONFIRMED": "1"})
        self.free_tier.start()
        self.addCleanup(self.free_tier.stop)
        self.story = {"content_id": "test-1", "kind": "authored_causal_story",
                      "production_ready": True, "title": "A Story",
                      "plot_fingerprint": "unique-plot",
                      "story_beats": [{"story_beat": "reveal", "speech": "hello"}]}

    def test_missing_key_fails_closed(self):
        with patch("astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]):
            result = assess(self.story, api_key="")
        self.assertFalse(result["approved"])
        self.assertIsNone(result["record"])

    def test_gemini_review_fails_closed_without_free_tier_confirmation(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]):
                result = assess(self.story, api_key="test",
                                transport=lambda request: self.fail("provider must not be called"))
        self.assertFalse(result["approved"])
        self.assertEqual(result["issues"], ["reviewer_unavailable"])
        self.assertIsNone(result["record"])

    def test_approval_uses_existing_manifest(self):
        response = {"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": '{"decision":"approve","reasons":["Clear causal narrative"]}'}]}}]}
        with patch("astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]), \
             patch("astra_v2.independent_editorial_reviewer.review_decision", return_value=[]) as gate:
            result = assess(self.story, api_key="test", transport=lambda request: response)
        self.assertTrue(result["approved"])
        self.assertEqual(result["record"]["decision"], "approve")
        self.assertEqual(len(result["record"]["story_sha256"]), 64)
        gate.assert_called_once()

    def test_rejection_does_not_produce_approval(self):
        response = {"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": '{"decision":"reject","reasons":["Incoherent ending"]}'}]}}]}
        with patch("astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]):
            result = assess(self.story, api_key="test", transport=lambda request: response)
        self.assertFalse(result["approved"])
        self.assertIsNone(result["record"])

    def test_incomplete_response_fails_closed(self):
        response = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]}
        with patch("astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]):
            result = assess(self.story, api_key="test", transport=lambda request: response)
        self.assertFalse(result["approved"])


    def test_groq_review_is_available_only_after_explicit_free_tier_confirmation(self):
        response = {"choices": [{"finish_reason": "stop", "message": {
            "content": '{"decision":"approve","reasons":["Clear causal narrative"]}'
        }}]}
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_FREE_CONFIRMED": "0",
            "ASTRA_GROQ_FREE_CONFIRMED": "1",
            "GROQ_API_KEY": "test-groq-key",
            "ASTRA_GROQ_MODEL": "llama-3.3-70b-versatile",
        }, clear=True), patch(
            "astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]
        ), patch(
            "astra_v2.independent_editorial_reviewer.review_decision", return_value=[]
        ):
            def transport(request):
                self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
                self.assertEqual(request.get_header("Authorization"), "Bearer test-groq-key")
                return response
            result = assess(self.story, transport=transport)
        self.assertTrue(result["approved"])
        self.assertIn("Groq", result["record"]["reviewer"])
        self.assertEqual(result["record"]["review_model"], "llama-3.3-70b-versatile")

    def test_groq_review_fails_closed_without_free_tier_confirmation(self):
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_FREE_CONFIRMED": "0",
            "ASTRA_GROQ_FREE_CONFIRMED": "0",
            "GROQ_API_KEY": "test-groq-key",
        }, clear=True), patch(
            "astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]
        ):
            result = assess(
                self.story,
                transport=lambda request: self.fail("provider must not be called"),
            )
        self.assertFalse(result["approved"])
        self.assertEqual(result["issues"], ["reviewer_unavailable"])
        self.assertIsNone(result["record"])

    def test_groq_rejection_never_creates_approval_record(self):
        response = {"choices": [{"finish_reason": "stop", "message": {
            "content": '{"decision":"reject","reasons":["Derivative premise"]}'
        }}]}
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_FREE_CONFIRMED": "0",
            "ASTRA_GROQ_FREE_CONFIRMED": "1",
            "GROQ_API_KEY": "test-groq-key",
        }, clear=True), patch(
            "astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]
        ):
            result = assess(self.story, transport=lambda request: response)
        self.assertFalse(result["approved"])
        self.assertIsNone(result["record"])
        self.assertIn("ai_editorial_rejection", result["issues"])



    def test_openrouter_free_review_uses_only_the_free_router_and_manifest_gate(self):
        import json
        response = {"choices": [{"finish_reason": "stop", "message": {
            "content": '{"decision":"approve","reasons":["Clear causal narrative"]}'
        }}]}
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_FREE_CONFIRMED": "0",
            "ASTRA_GROQ_FREE_CONFIRMED": "0",
            "ASTRA_OPENROUTER_ENABLED": "1",
            "OPENROUTER_API_KEY": "test-openrouter-key",
            "ASTRA_OPENROUTER_MODEL": "openrouter/free",
        }, clear=True), patch(
            "astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]
        ), patch(
            "astra_v2.independent_editorial_reviewer.review_decision", return_value=[]
        ) as gate:
            def transport(request):
                self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/chat/completions")
                self.assertEqual(request.get_header("Authorization"), "Bearer test-openrouter-key")
                body = json.loads(request.data.decode("utf-8"))
                self.assertEqual(body["model"], "openrouter/free")
                self.assertEqual(body["response_format"], {"type": "json_object"})
                return response
            result = assess(self.story, transport=transport)
        self.assertTrue(result["approved"])
        self.assertIn("Openrouter", result["record"]["reviewer"])
        self.assertEqual(result["record"]["review_model"], "openrouter/free")
        gate.assert_called_once()

    def test_openrouter_review_fails_closed_without_key_or_free_model(self):
        with patch.dict(os.environ, {
            "ASTRA_GEMINI_FREE_CONFIRMED": "0",
            "ASTRA_GROQ_FREE_CONFIRMED": "0",
            "ASTRA_OPENROUTER_ENABLED": "1",
            "OPENROUTER_API_KEY": "test-openrouter-key",
            "ASTRA_OPENROUTER_MODEL": "paid/model",
        }, clear=True), patch(
            "astra_v2.independent_editorial_reviewer.candidate_issues", return_value=[]
        ):
            result = assess(self.story, transport=lambda request: self.fail("must fail closed"))
        self.assertFalse(result["approved"])
        self.assertEqual(result["issues"], ["reviewer_unavailable"])
        self.assertIsNone(result["record"])

if __name__ == "__main__":
    unittest.main()
