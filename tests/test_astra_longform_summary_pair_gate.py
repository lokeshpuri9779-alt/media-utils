"""Regression tests separating source-led eligibility from long-form availability."""
import unittest

from longform_trends import available, sourced_topics, story_candidate


def _article(title, domain, summary=""):
    return {
        "title": title,
        "url": f"https://{domain}/story",
        "source": domain.split(".")[0].title(),
        "publisher_domain": domain,
        "summary": summary,
    }


class LongformSummaryPairGateTests(unittest.TestCase):
    def test_two_later_summaries_are_selected_when_first_two_are_headlines_only(self):
        item = {
            "title": "Mars mission",
            "traffic": "20K+",
            "news": [
                _article("Mars mission launch update", "one.example"),
                _article("Mars mission orbit update", "two.example"),
                _article("Mars mission science report", "three.example",
                         "The mission team confirmed the spacecraft reached orbit and outlined the next observation phase."),
                _article("Mars mission researchers explain results", "four.example",
                         "Researchers described the latest mission results and confirmed the planned measurements for the next phase."),
            ],
        }
        candidate = story_candidate([item])
        self.assertIsNotNone(candidate)
        self.assertEqual([source["source"] for source in candidate["sources"]], ["Three", "Four"])
        self.assertTrue(available([item]))

    def test_one_summary_and_one_headline_keeps_source_led_gate_but_allows_longform(self):
        item = {
            "title": "Mars mission",
            "traffic": "20K+",
            "news": [
                _article("Mars mission launch update", "one.example",
                         "The mission team confirmed the spacecraft reached orbit and outlined the next observation phase."),
                _article("Mars mission orbit update", "two.example"),
            ],
        }
        candidate = sourced_topics([item])[0]
        self.assertEqual(len(candidate["sources"]), 2)
        self.assertEqual(sum(bool(source["summary"]) for source in candidate["sources"]), 1)
        self.assertIsNone(story_candidate([item]))
        self.assertTrue(available([item]))


if __name__ == "__main__":
    unittest.main()
