"""Regression tests for long-form source-summary eligibility."""
from longform_trends import available, sourced_topics, story_candidate


def _article(title, domain, summary=""):
    return {
        "title": title,
        "url": f"https://{domain}/story",
        "source": domain.split(".")[0].title(),
        "publisher_domain": domain,
        "summary": summary,
    }


def test_two_later_summaries_are_selected_when_first_two_are_headlines_only():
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
    assert candidate is not None
    assert [source["source"] for source in candidate["sources"]] == ["Three", "Four"]
    assert available([item])


def test_one_summary_and_one_headline_only_fails_closed():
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
    assert len(candidate["sources"]) == 2
    assert sum(bool(source["summary"]) for source in candidate["sources"]) == 1
    assert story_candidate([item]) is None
    assert not available([item])
