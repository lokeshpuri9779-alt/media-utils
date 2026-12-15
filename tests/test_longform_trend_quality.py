"""Regression tests for source-optional trend episodes and title packaging."""
import unittest
from unittest.mock import patch

import longform_trends


class LongformTrendQualityTests(unittest.TestCase):
    def test_title_template_is_grammatical_for_plural_topic(self):
        self.assertEqual(
            longform_trends._trend_title("symbols"),
            "A closer look at symbols | RAYVAN",
        )

    def test_title_template_handles_singular_topic(self):
        self.assertEqual(
            longform_trends._trend_title("Quebec"),
            "A closer look at Quebec | RAYVAN",
        )

    def test_title_template_has_safe_empty_fallback(self):
        self.assertEqual(
            longform_trends._trend_title("  "),
            "A closer look at the story | RAYVAN",
        )

    @patch("longform_trends.longform_candidate")
    def test_build_plan_allows_missing_second_publisher_summary(self, candidate):
        candidate.return_value = {
            "topic": "symbols",
            "headline": "Quebec court ruling on religious symbols",
            "source_names": "The New York Times / BBC",
            "source": "news",
            "sources": [
                {
                    "source": "The New York Times",
                    "published": "2026-11-27",
                    "summary": "A detailed report about the court ruling and its legal context.",
                    "url": "https://example.com/one",
                },
                {
                    "source": "BBC",
                    "published": "2026-11-27",
                    "summary": "",
                    "url": "https://example.com/two",
                },
            ],
        }
        plan, topics = longform_trends.build_plan([])
        self.assertEqual(len(plan), 8)
        self.assertEqual(topics[0]["topic"], "symbols")

    def test_quality_gate_allows_one_usable_summary(self):
        plan = [{"story_beat": "promise"}]
        topics = [{
            "sources": [
                {"summary": "A sufficiently detailed independent source summary."},
                {"summary": ""},
            ]
        }]
        plan = [
            {"story_beat": beat, "visual": visual}
            for beat, visual in [
                ("promise", "signal"), ("catalyst", "screen"), ("context", "map"),
                ("evidence", "evidence"), ("complication", "contrast"),
                ("implication", "impact"), ("outlook", "timeline"), ("takeaway", "payoff")
            ]
        ]
        report = longform_trends.long_quality_gate(plan, topics)
        self.assertGreaterEqual(report["score"], 85)


if __name__ == "__main__":
    unittest.main()
