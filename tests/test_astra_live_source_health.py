import unittest

from tools.astra_live_source_health import summarize_topics


class LiveSourceHealthTests(unittest.TestCase):
    def test_two_distinct_publisher_summaries_meet_gate(self):
        rows = [{"title": "Mars mission", "news": [
            {"publisher_domain": "alpha.example", "summary": "A" * 80},
            {"publisher_domain": "beta.example", "summary": "B" * 80},
        ]}]
        result = summarize_topics(rows)[0]
        self.assertTrue(result["two_publisher_gate_met"])
        self.assertEqual(result["distinct_summary_publishers"], 2)
        self.assertEqual(result["usable_summaries"], 2)

    def test_one_summary_and_one_headline_do_not_meet_gate(self):
        rows = [{"title": "Mars mission", "news": [
            {"publisher_domain": "alpha.example", "summary": "A" * 80},
            {"publisher_domain": "beta.example", "summary": ""},
        ]}]
        result = summarize_topics(rows)[0]
        self.assertFalse(result["two_publisher_gate_met"])
        self.assertEqual(result["distinct_summary_publishers"], 1)

    def test_two_urls_from_same_publisher_count_once(self):
        rows = [{"title": "Mars mission", "news": [
            {"publisher_domain": "alpha.example", "summary": "A" * 80},
            {"publisher_domain": "alpha.example", "summary": "B" * 80},
        ]}]
        result = summarize_topics(rows)[0]
        self.assertFalse(result["two_publisher_gate_met"])
        self.assertEqual(result["distinct_summary_publishers"], 1)

    def test_missing_publisher_identity_is_not_counted(self):
        rows = [{"title": "Mars mission", "news": [
            {"summary": "A" * 80},
            {"publisher_domain": "beta.example", "summary": "B" * 80},
        ]}]
        result = summarize_topics(rows)[0]
        self.assertFalse(result["two_publisher_gate_met"])
        self.assertEqual(result["distinct_summary_publishers"], 1)


if __name__ == "__main__":
    unittest.main()
