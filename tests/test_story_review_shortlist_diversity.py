import json
from astra_v2.story_review_shortlist import shortlist


def test_shortlist_skips_repeated_titles_and_keeps_unapproved(tmp_path):
    titles = ["Repeated Story", " repeated story ", "Unique Story"]
    stories = [{"content_id": f"story-{i}", "title": title,
                "production_ready": False, "story_beats": [{"speech": title}]}
               for i, title in enumerate(titles)]
    audits = [{"content_id": story["content_id"],
               "editorial_issues": ["human_or_model_editorial_review_required"],
               "publication_rejection": "unreviewed_causal_draft"}
              for story in stories]
    ledger, review, output = (tmp_path / name for name in
                              ("ledger.json", "review.json", "shortlist.json"))
    ledger.write_text(json.dumps({"proposals": stories}))
    review.write_text(json.dumps({"proposals": audits}))
    result = shortlist(ledger, review, output)
    assert result["candidate_count"] == 2
    assert [item["content_id"] for item in result["review_candidates"]] == ["story-0", "story-2"]
    assert all(item["production_ready"] is False and
               item["eligible_for_automatic_publishing"] is False
               for item in result["review_candidates"])
    assert result["publication_enabled"] is False



def test_shortlist_round_robins_genres_without_approval(tmp_path):
    stories = []
    audits = []
    for genre, count in (("mystery", 8), ("science", 2), ("comedy", 1)):
        for index in range(count):
            story = {
                "content_id": f"{genre}-{index}",
                "title": f"{genre} story {index}",
                "genre": genre,
                "production_ready": False,
                "story_beats": [{"speech": f"{genre} beat {index}"}],
            }
            stories.append(story)
            audits.append({
                "content_id": story["content_id"],
                "editorial_issues": ["human_or_model_editorial_review_required"],
                "publication_rejection": "unreviewed_causal_draft",
            })
    ledger, review, output = (tmp_path / name for name in
                              ("ledger-balanced.json", "review-balanced.json", "shortlist-balanced.json"))
    ledger.write_text(json.dumps({"proposals": stories}))
    review.write_text(json.dumps({"proposals": audits}))
    result = shortlist(ledger, review, output, limit=6)
    genres = [item["genre"] for item in result["review_candidates"]]
    assert genres == ["comedy", "science", "mystery", "science", "mystery", "mystery"]
    assert result["genre_counts"] == {"comedy": 1, "mystery": 3, "science": 2}
    assert result["approved_for_production"] == 0
    assert result["publication_enabled"] is False
    assert all(item["production_ready"] is False and
               item["eligible_for_automatic_publishing"] is False
               for item in result["review_candidates"])
