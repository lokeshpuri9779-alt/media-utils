import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from astra_v2.production_readiness import assess, GATES, _load_story_history
from astra_v2.autonomous_story_proposals import proposal


class ProductionReadinessTests(unittest.TestCase):
    def test_all_eight_gates_reported(self):
        result = assess()
        self.assertEqual(set(GATES), set(result) - {"end_to_end_verified"})
        self.assertFalse(result["end_to_end_verified"])
        self.assertFalse(result["youtube_publication"]["passed"])

    def test_story_history_loader_reads_jsonl_records(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.jsonl"
            history_path.write_text(
                '{"content_id":"old-1","premise":"first"}\\n'
                '{"content_id":"old-2","premise":"second"}\\n',
                encoding="utf-8",
            )
            history = _load_story_history(history_path)
        self.assertEqual([item["content_id"] for item in history], ["old-1", "old-2"])

    def test_story_history_loader_fails_closed_on_malformed_json(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.jsonl"
            history_path.write_text('{"content_id":"ok"}\\nnot-json\\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "line 2"):
                _load_story_history(history_path)

    def test_story_history_loader_rejects_non_object_records(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.jsonl"
            history_path.write_text('[]\\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                _load_story_history(history_path)

    def test_unreviewed_proposals_cannot_be_approved(self):
        result = assess(proposal(0))
        self.assertFalse(result["editorial_approval"]["passed"])
        self.assertFalse(result["approved_story_supply"]["passed"])
        self.assertFalse(result["end_to_end_verified"])

    def test_unverified_metrics_do_not_imply_publication(self):
        result = assess(metrics={"video_id": "test", "measured_at": "2026-01-01"})
        self.assertFalse(result["youtube_publication"]["passed"])
        self.assertFalse(result["end_to_end_verified"])

    def test_configured_free_provider_passes_generation_capability_gate(self):
        with patch.dict(os.environ, {
            "ASTRA_OPENROUTER_ENABLED": "1",
            "OPENROUTER_API_KEY": "test-key",
        }, clear=True):
            result = assess()
        self.assertTrue(result["ai_generation"]["passed"])
        self.assertEqual(result["ai_generation"]["reason"], "free_remote_provider_enabled")

    def test_verified_local_qwen_runtime_passes_generation_capability_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "Qwen3-4B-Q4_K_M.gguf"
            model.write_bytes(b"test model placeholder")
            modules = {"llama_cpp": ModuleType("llama_cpp"), "huggingface_hub": ModuleType("huggingface_hub")}
            with patch.dict(os.environ, {"ASTRA_LOCAL_QWEN_MODEL_PATH": str(model)}, clear=True), patch.dict(sys.modules, modules):
                result = assess()
            self.assertTrue(result["ai_generation"]["passed"])
            self.assertEqual(result["ai_generation"]["reason"], "local_qwen_runtime_verified")

    def test_local_qwen_path_without_runtime_does_not_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "Qwen3-4B-Q4_K_M.gguf"
            model.write_bytes(b"test model placeholder")
            with patch.dict(os.environ, {"ASTRA_LOCAL_QWEN_MODEL_PATH": str(model)}, clear=True), patch.dict(sys.modules, {"llama_cpp": None, "huggingface_hub": None}):
                result = assess()
            self.assertFalse(result["ai_generation"]["passed"])

    def test_paid_openai_opt_in_alone_does_not_pass_free_provider_gate(self):
        with patch.dict(os.environ, {
            "ASTRA_OPENAI_ENABLED": "1",
            "ASTRA_OPENAI_ALLOW_PAID_API": "1",
            "OPENAI_API_KEY": "test-key",
        }, clear=True):
            result = assess()
        self.assertFalse(result["ai_generation"]["passed"])
        self.assertEqual(result["ai_generation"]["reason"], "no_free_provider_enabled_or_local_runtime_unverified")


if __name__ == "__main__":
    unittest.main()
