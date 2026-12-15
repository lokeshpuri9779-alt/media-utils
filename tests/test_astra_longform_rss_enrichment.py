"""Offline regression tests for bounded long-form RSS enrichment."""
import io
import unittest
import urllib.error
from unittest.mock import patch

from astra_v2.trend_source_collector import (_ArticleText, _fetch, _parse_feed,
                                             _reader_summary_from_text, _source_error_label,
                                             enrich_trends)
from longform_trends import (build_plan, long_quality_gate, retention_contract,
                             sourced_topics, story_candidate, available,
                             _compact_source_card_summary)


class LongformRssEnrichmentTests(unittest.TestCase):
    def test_source_error_diagnostic_exposes_http_status_without_url(self):
        error = urllib.error.HTTPError(
            "https://publisher.example/private/path", 403, "blocked", {}, None
        )
        self.assertEqual(_source_error_label(error), "HTTPError(status=403)")
        self.assertNotIn("publisher.example", _source_error_label(error))

    @patch("astra_v2.trend_source_collector.time.sleep")
    @patch("astra_v2.trend_source_collector.urllib.request.urlopen")
    def test_public_feed_fetch_retries_transient_server_error(self, urlopen, sleep):
        urlopen.side_effect = [
            urllib.error.HTTPError("https://example.org/feed", 503, "busy", {}, None),
            io.BytesIO(b"<rss/>"),
        ]
        self.assertEqual(_fetch("https://example.org/feed"), b"<rss/>")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(0.5)

    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_attaches_summary_publisher_domain_and_date(self, parse_feed):
        article = {
            "title": "Mars mission reaches new milestone",
            "url": "https://news.google.com/rss/articles/example",
            "publisher": "Example Science",
            "publisher_domain": "science.example",
            "published": "2026-11-25T10:00:00+00:00",
            "summary": "<p>Mission team reports a new milestone and explains the confirmed next phase of the spacecraft programme.</p>",
        }
        # One publisher is not enough for the two-source gate, so Bing is
        # queried as a supplement; this fixture deliberately returns no second source.
        parse_feed.side_effect = [[article], []]
        result = enrich_trends([{"title": "Mars mission", "news": []}])
        article = result[0]["news"][0]
        self.assertEqual(article["source"], "Example Science")
        self.assertEqual(article["publisher_domain"], "science.example")
        self.assertIn("new milestone", article["summary"])
        self.assertTrue(article["published"])
        self.assertEqual(parse_feed.call_count, 2)

    def test_article_parser_prefers_publisher_description_metadata(self):
        parser = _ArticleText()
        parser.feed('<html><head><meta property="og:description" content="A publisher-authored summary with enough detail to explain the reported development and its context."></head><body><p>A longer paragraph that is not selected when explicit publisher metadata exists.</p></body></html>')
        self.assertTrue(parser.meta)
        self.assertIn("publisher-authored summary", parser.meta[0])

    def test_reader_fallback_extracts_source_paragraphs_not_metadata(self):
        source = """Title: Example article
URL Source: https://publisher.example/story
Markdown Content:
# Example article

The publisher reports that the spacecraft reached orbit after a successful launch. The team confirmed the next observation phase and described the mission timeline in its latest statement.

A second paragraph adds source context and explains what the mission team plans to measure next."""
        summary = _reader_summary_from_text(source)
        self.assertIn("spacecraft reached orbit", summary)
        self.assertNotIn("URL Source", summary)
        self.assertLessEqual(len(summary), 500)

    @patch("astra_v2.trend_source_collector._fetch")
    def test_bing_rss_redirect_is_unwrapped_to_publisher_url(self, fetch):
        fetch.return_value = b"""<rss><channel><item>
        <title>Mars mission reaches orbit</title>
        <link>https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fpublisher.example%2Fstory</link>
        <description>Publisher summary describes the spacecraft reaching orbit and the next phase of the mission.</description>
        <source url="https://publisher.example">Publisher A</source>
        <pubDate>Wed, 25 Nov 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>"""
        rows = _parse_feed("https://www.bing.com/news/search?q=mars&format=rss")
        self.assertEqual(rows[0]["url"], "https://publisher.example/story")
        self.assertEqual(rows[0]["publisher"], "Publisher A")
        self.assertIn("spacecraft reaching orbit", rows[0]["summary"])

    @patch("astra_v2.trend_source_collector._publisher_page_summary")
    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_bing_rss_fallback_supplies_source_summary_when_google_is_unavailable(
            self, parse_feed, page_summary):
        page_summary.return_value = ""
        parse_feed.side_effect = [
            OSError("Google News unavailable"),
            [{
                "title": "Mars mission reaches orbit",
                "url": "https://publisher.example/story",
                "publisher": "Publisher A",
                "publisher_domain": "publisher.example",
                "published": "2026-11-25",
                "summary": "Publisher reports the spacecraft reached orbit and outlines the next observation phase.",
            }],
        ]
        result = enrich_trends([{"title": "Mars mission", "news": []}])
        self.assertIn("spacecraft reached orbit", result[0]["news"][0]["summary"])
        self.assertEqual(parse_feed.call_count, 2)

    @patch("astra_v2.trend_source_collector._publisher_page_summary",
           return_value="Publisher page describes the confirmed development and gives substantive context for the reported event.")
    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_enrichment_recovers_missing_rss_summary_from_publisher_page(self, parse_feed, page_summary):
        parse_feed.return_value = [{
            "title": "Mars mission reaches orbit", "url": "https://publisher.example/story",
            "publisher": "Publisher A", "publisher_domain": "publisher.example",
            "published": "2026-11-25", "summary": "",
        }]
        result = enrich_trends([{"title": "Mars mission", "news": []}])
        self.assertIn("confirmed development", result[0]["news"][0]["summary"])
        page_summary.assert_called_once_with("https://publisher.example/story", "Mars mission reaches orbit")

    @patch("astra_v2.trend_source_collector._publisher_page_summary", return_value="")
    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_preserves_existing_links_and_deduplicates_urls(self, parse_feed, page_summary):
        existing = {"title": "Mars mission update", "url": "https://example.org/a", "source": "Example"}
        parse_feed.return_value = [
            {"title": "Duplicate", "url": "https://example.org/a", "publisher": "Example"},
            {"title": "Second report", "url": "https://other.org/b", "publisher": "Other",
             "publisher_domain": "other.org", "summary": "Context"},
        ]
        result = enrich_trends([{"title": "Mars mission", "news": [existing]}])
        self.assertEqual(len(result[0]["news"]), 2)
        self.assertEqual(result[0]["news"][0], existing)
        self.assertEqual(result[0]["news"][1]["source"], "Other")

    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_limits_network_enrichment_to_four_topics(self, parse_feed):
        parse_feed.return_value = []
        enrich_trends([{"title": f"Topic {i}", "news": []} for i in range(8)])
        self.assertEqual(parse_feed.call_count, 8)  # Google News plus Bing RSS fallback per topic


    def test_sentence_excerpt_never_cuts_a_source_sentence(self):
        from longform_trends import _sentence_excerpt
        source = ("The mission team confirmed that the spacecraft reached orbit. "
                  "The next observation phase begins after instrument checks. "
                  "A third sentence describes the longer programme.")
        excerpt = _sentence_excerpt(source, max_words=10)
        self.assertEqual(
            excerpt,
            "The mission team confirmed that the spacecraft reached orbit."
        )
        self.assertTrue(excerpt.endswith("."))
        self.assertNotIn("observation phase", excerpt)

    def test_sentence_excerpt_keeps_one_long_sentence_intact(self):
        from longform_trends import _sentence_excerpt
        source = ("The mission team confirmed that the spacecraft reached orbit after "
                  "a successful launch and completed its initial communications checks.")
        excerpt = _sentence_excerpt(source, max_words=5)
        self.assertEqual(excerpt, source)
        self.assertTrue(excerpt.endswith("."))

    def test_source_card_summary_is_bounded_for_fixed_visual_box(self):
        summary = ("All 32 teams are still alive in the playoff race, but only "
                   "one team can win the championship after a long season.")
        compact = _compact_source_card_summary(summary)
        self.assertLessEqual(len(compact), 72)
        self.assertTrue(compact.endswith("…"))
        self.assertTrue(compact.startswith("All 32 teams are still alive"))

    def test_renderer_retains_summary_and_publisher_domain(self):
        item = {
            'title': 'Mars mission', 'traffic': '20K+',
            'news': [
                {'title': 'Mars mission reaches orbit', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'publisher-a.com',
                 'summary': '<p>Mission reaches orbit.</p>', 'published': '2026-11-25'},
                {'title': 'Mars mission science update', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'publisher-b.com',
                 'summary': 'Scientists describe the next phase.', 'published': '2026-11-24'},
            ],
        }
        candidate = sourced_topics([item])[0]
        self.assertEqual(len(candidate['sources']), 2)
        self.assertIn('Mission reaches orbit', candidate['sources'][0]['summary'])
        self.assertEqual(candidate['sources'][0]['published'], '2026-11-25')
    def test_story_plan_uses_source_led_distinct_beats_and_thumbnail_hook(self):
        item = {
            'title': 'Mars mission', 'traffic': '20K+',
            'news': [
                {'title': 'Mars mission reaches orbit after launch', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'publisher-a.com',
                 'summary': 'Mission team reports spacecraft reached orbit after a successful launch.',
                 'published': '2026-11-25'},
                {'title': 'Mars mission scientists describe orbit milestone', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'publisher-b.com',
                 'summary': 'Scientists describe the orbit milestone and the next planned observation phase.',
                 'published': '2026-11-24'},
            ],
        }
        plan, topics = build_plan([item])
        self.assertEqual(len(plan), 8)
        self.assertEqual(len({x['story_beat'] for x in plan}), 8)
        self.assertIn('spacecraft reached orbit', plan[3]['speech'])
        self.assertIn('Publisher B adds', plan[4]['speech'])
        self.assertEqual([card['name'] for card in plan[3]['source_cards']],
                         ['Publisher A', 'Publisher B'])
        self.assertIn('spacecraft reached orbit', plan[3]['source_cards'][0]['summary'])
        self.assertEqual(plan[2]['visual'], 'map')
        self.assertEqual(plan[5]['visual'], 'impact')
        self.assertEqual(plan[6]['visual'], 'timeline')
        self.assertIn('MARS MISSION REACHES ORBIT', topics[0]['thumbnail_copy'])
        report = long_quality_gate(plan, topics)
        self.assertGreaterEqual(report['score'], 85)
        self.assertEqual(report['usable_summary_count'], 2)
        self.assertIn('what do the reports actually confirm', plan[0]['speech'].lower())
        self.assertIn('Publisher A reports:', plan[0]['speech'])
        self.assertIn('spacecraft reached orbit', plan[0]['speech'])
        self.assertLessEqual(len(plan[0]['speech'].split()), 45)
        self.assertIn('what can we actually say', plan[-1]['speech'].lower())
        self.assertIn('we opened with this reported detail', plan[-1]['speech'].lower())
        self.assertLessEqual(len(plan[-1]['speech'].split()), 55)
        self.assertLessEqual(len(plan[3]['speech'].split()), 115)
        retention = retention_contract(plan)
        self.assertLessEqual(retention['opening_words'], 45)
        self.assertEqual(retention['distinct_beats'], 8)

    def test_retention_contract_rejects_opening_without_a_question(self):
        plan = [
            {'speech': 'This is the reported headline.', 'story_beat': 'promise'},
            {'speech': 'Context.', 'story_beat': 'context'},
            {'speech': 'The ending actually say reported but unconfirmed.', 'story_beat': 'takeaway'},
        ]
        with self.assertRaisesRegex(RuntimeError, 'opening must establish'):
            retention_contract(plan)

    def test_source_selector_keeps_summary_requirement_but_longform_does_not(self):
        items = [
            {
                'title': 'Mars mission', 'traffic': '90K+',
                'news': [
                    {'title': 'Mars mission reaches orbit', 'url': 'https://news.google.com/a',
                     'source': 'Mars Publisher A', 'publisher_domain': 'mars-a.com'},
                    {'title': 'Mars mission science update', 'url': 'https://news.google.com/b',
                     'source': 'Mars Publisher B', 'publisher_domain': 'mars-b.com'},
                ],
            },
            {
                'title': 'Europa mission', 'traffic': '20K+',
                'news': [
                    {'title': 'Europa mission probe begins survey', 'url': 'https://news.google.com/c',
                     'source': 'Europa Publisher A', 'publisher_domain': 'europa-a.com',
                     'summary': 'The mission team says the probe has begun its planned survey of the moon. '
                                'The published update describes the first observation sequence.'},
                    {'title': 'Europa mission scientists outline next phase', 'url': 'https://news.google.com/d',
                     'source': 'Europa Publisher B', 'publisher_domain': 'europa-b.com',
                     'summary': 'Scientists outline the next phase of the Europa mission and the measurements '
                                'planned during the coming observation window.'},
                ],
            },
        ]
        candidate = story_candidate(items)
        self.assertEqual(candidate['topic'], 'Europa mission')
        self.assertTrue(available(items))
        plan, topics = build_plan(items)
        self.assertIn('Mars mission', plan[0]['speech'])
        self.assertEqual(topics[0]['topic'], 'Mars mission')


    def test_longform_does_not_reject_topic_based_on_source_claim_conflict(self):
        item = {
            'title': 'Butterball turkey recall', 'traffic': '90K+',
            'news': [
                {'title': 'Butterball plant salmonella findings', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'a.com',
                 'summary': 'Inspectors reported elevated salmonella findings; the plant is not required to recall products.'},
                {'title': 'Butterball facility inspection update', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'b.com',
                 'summary': 'The report describes inspection findings and says no recall was ordered.'},
            ],
        }
        self.assertIsNone(story_candidate([item]))
        plan, topics = build_plan([item])
        self.assertEqual(len(plan), 8)
        self.assertEqual(topics[0]['topic'], 'Butterball turkey recall')

    def test_story_candidate_keeps_source_claim_gate_for_other_workflows(self):
        item = {
            'title': 'Company bankruptcy', 'traffic': '50K+',
            'news': [
                {'title': 'Company reports quarterly losses', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'a.com',
                 'summary': 'The company reported quarterly losses and revised its annual outlook.'},
                {'title': 'Company shares fall after earnings', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'b.com',
                 'summary': 'Shares declined after the company released its earnings report.'},
            ],
        }
        self.assertIsNone(story_candidate([item]))

    def test_story_candidate_allows_supported_non_negated_claim(self):
        item = {
            'title': 'Product recall', 'traffic': '50K+',
            'news': [
                {'title': 'Product recall announced', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'a.com',
                 'summary': 'The manufacturer announced a product recall after safety testing.'},
                {'title': 'Product recall details published', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'b.com',
                 'summary': 'The recall covers specific batches of the product.'},
            ],
        }
        self.assertIsNotNone(story_candidate([item]))

    def test_longform_plan_allows_headlines_without_summaries(self):
        item = {
            'title': 'Mars mission', 'traffic': '20K+',
            'news': [
                {'title': 'Mars mission reaches orbit', 'url': 'https://news.google.com/a',
                 'source': 'Publisher A', 'publisher_domain': 'publisher-a.com'},
                {'title': 'Mars mission science update', 'url': 'https://news.google.com/b',
                 'source': 'Publisher B', 'publisher_domain': 'publisher-b.com'},
            ],
        }
        plan, topics = build_plan([item])
        self.assertEqual(len(plan), 8)
        self.assertEqual(topics[0]['topic'], 'Mars mission')

    @patch("astra_v2.trend_source_collector._publisher_page_summary", return_value="")
    @patch("astra_v2.trend_source_collector._parse_feed")
    def test_bing_supplements_partial_google_summary_coverage(self, parse_feed, page_summary):
        parse_feed.side_effect = [
            [
                {"title": "Mars mission reaches orbit", "url": "https://a.example/story",
                 "publisher": "Publisher A", "publisher_domain": "a.example",
                 "summary": "The mission team confirmed the spacecraft reached orbit and outlined the next observation phase."},
                {"title": "Mars mission science update", "url": "https://b.example/story",
                 "publisher": "Publisher B", "publisher_domain": "b.example", "summary": ""},
            ],
            [
                {"title": "Mars mission researchers explain milestone", "url": "https://c.example/story",
                 "publisher": "Publisher C", "publisher_domain": "c.example",
                 "summary": "Researchers described the mission milestone and confirmed the measurements planned for its next phase."},
            ],
        ]
        result = enrich_trends([{"title": "Mars mission", "news": []}])
        candidate = story_candidate(result)
        self.assertIsNotNone(candidate)
        self.assertEqual({source["source"] for source in candidate["sources"]},
                         {"Publisher A", "Publisher C"})
        self.assertEqual(parse_feed.call_count, 2)

    @patch("astra_v2.trend_source_collector._parse_feed", side_effect=OSError("offline"))
    def test_feed_failure_keeps_original_trend(self, parse_feed):
        original = {"title": "Mars mission", "news": []}
        result = enrich_trends([original])
        self.assertEqual(result[0]["title"], "Mars mission")
        self.assertEqual(result[0]["news"], [])


if __name__ == "__main__":
    unittest.main()
