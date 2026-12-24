"""Offline tests for bounded multi-query source collection."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from astra_v2 import trend_source_collector as collector


class TrendSourceCollectorQueryTests(unittest.TestCase):
    def test_lane_queries_are_distinct_and_bounded(self):
        queries = collector._query_variants("science_explained")
        self.assertEqual(len(queries), 3)
        self.assertEqual(len({q.casefold() for q in queries}), 3)
        self.assertIn("science research discovery", queries)

    def test_collect_uses_multiple_google_and_bing_variants(self):
        calls = []

        def fake_feed(url, limit=10):
            calls.append(url)
            query = parse_qs(urlsplit(url).query).get("q", [""])[0]
            domain = "publisher" + str(len(calls)) + ".example"
            return [{
                "title": "Research explains a new scientific discovery",
                "url": "https://" + domain + "/article",
                "published": "2026-12-20T00:00:00+00:00",
                "publisher": domain,
                "publisher_domain": domain,
                "summary": (
                    "Researchers describe detailed experimental results and "
                    "explain the methods, evidence, limitations and implications "
                    "for future scientific work across several related fields."
                ),
                "query_used": query,
            }]

        with tempfile.TemporaryDirectory() as tmp:
            output = str(Path(tmp) / "sources.json")
            with patch.object(collector, "_parse_feed", side_effect=fake_feed):
                with patch.object(collector, "_publisher_page_summary", return_value=""):
                    rows = collector.collect("science_explained", output)

        google_calls = [u for u in calls if "news.google.com" in u]
        bing_calls = [u for u in calls if "bing.com" in u]
        self.assertEqual(len(google_calls), 3)
        self.assertEqual(len(bing_calls), 3)
        self.assertGreaterEqual(len(rows), 2)

    def test_parse_bing_redirect_uses_article_host_when_source_url_is_wrapper(self):
        feed = b"""<?xml version='1.0' encoding='UTF-8'?>
        <rss><channel><item>
          <title>Publisher article about science</title>
          <link>https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fpublisher.example%2Farticle</link>
          <source url="https://www.bing.com/news/search">Publisher Example</source>
          <description>A substantive publisher summary with methods, results, context and limitations.</description>
        </item></channel></rss>"""
        with patch.object(collector, "_fetch", return_value=feed):
            rows = collector._parse_feed("https://www.bing.com/news/search?format=rss", 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://publisher.example/article")
        self.assertEqual(rows[0]["publisher_domain"], "publisher.example")

    def test_collect_prioritizes_bing_publisher_snippets_before_google_wrappers(self):
        google_rows = [
            {
                "title": f"Google result {index} with headline only",
                "url": f"https://news.google.com/rss/articles/{index}",
                "published": "2026-12-20T00:00:00+00:00",
                "publisher": "Google News",
                "publisher_domain": f"publisher{index}.example",
                "summary": "A headline-only result that should not be used as source evidence.",
            }
            for index in range(15)
        ]
        bing_rows = [
            {
                "title": f"Publisher article {index} about scientific research",
                "url": f"https://bing-publisher{index}.example/article",
                "published": "2026-12-20T00:00:00+00:00",
                "publisher": f"Bing Publisher {index}",
                "publisher_domain": f"bing-publisher{index}.example",
                "summary": (
                    "This publisher-authored summary describes the research methods, "
                    "the scientific findings, the study limitations and the broader "
                    "context with substantive details beyond the headline."
                ),
            }
            for index in range(3)
        ]

        def fake_feed(url, limit=10):
            return bing_rows if "bing.com" in url else google_rows

        def resolve(url, publisher_domain=""):
            return "" if "news.google.com" in url else url

        with tempfile.TemporaryDirectory() as tmp:
            output = str(Path(tmp) / "sources.json")
            with patch.object(collector, "_parse_feed", side_effect=fake_feed):
                with patch.object(collector, "_resolve_publisher_url", side_effect=resolve):
                    with patch.object(collector, "_publisher_page_summary", return_value=""):
                        rows = collector.collect("science_explained", output)

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["publisher_domain"], "bing-publisher0.example")

    def test_collect_resolves_google_news_redirects_and_keeps_only_publisher_evidence(self):
        row = {
            "title": "Indian Ocean shipping routes",
            "url": "https://news.google.com/rss/articles/example",
            "published": "2026-12-20T00:00:00+00:00",
            "publisher": "Example Publisher",
            "publisher_domain": "publisher.example",
            "summary": "<a href='https://news.google.com/rss/articles/example'>Indian Ocean shipping routes</a>",
        }
        summary = (
            "This detailed publisher summary explains the shipping routes, "
            "seasonal circulation patterns, coastal geography and trade context "
            "with substantive details beyond the headline for readers."
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = str(Path(tmp) / "sources.json")
            with patch.object(collector, "_parse_feed", return_value=[row]):
                with patch.object(
                    collector, "_resolve_publisher_url",
                    return_value="https://www.publisher.example/article",
                ):
                    with patch.object(collector, "_publisher_page_summary", return_value=summary):
                        rows = collector.collect("geography_gk", output)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://www.publisher.example/article")
        self.assertEqual(rows[0]["publisher_domain"], "publisher.example")
        self.assertEqual(rows[0]["summary"], summary)

    def test_collect_drops_unresolved_redirect_and_headline_only_sources(self):
        row = {
            "title": "Indian Ocean",
            "url": "https://news.google.com/rss/articles/example",
            "published": "2026-12-20T00:00:00+00:00",
            "publisher": "Example Publisher",
            "publisher_domain": "publisher.example",
            "summary": "<a href='https://news.google.com/rss/articles/example'>Indian Ocean</a>",
        }
        with tempfile.TemporaryDirectory() as tmp:
            output = str(Path(tmp) / "sources.json")
            with patch.object(collector, "_parse_feed", return_value=[row]):
                with patch.object(collector, "_resolve_publisher_url", return_value=""):
                    rows = collector.collect("geography_gk", output)
        self.assertEqual(rows, [])

    def test_trending_collection_falls_back_when_google_trends_rss_fails(self):
        calls = []

        def fake_feed(url, limit=10):
            calls.append(url)
            if url == collector.TRENDS_URL:
                raise RuntimeError("Google Trends unavailable")
            if "news.google.com/rss/search" in url:
                return [{
                    "title": "India technology policy update",
                    "url": "https://publisher.example/article",
                    "published": "2026-12-20T00:00:00+00:00",
                    "publisher": "Publisher",
                    "publisher_domain": "publisher.example",
                    "summary": (
                        "A detailed publisher summary explains the policy context, "
                        "affected sectors, implementation details and next steps."
                    ),
                }]
            return []

        with tempfile.TemporaryDirectory() as tmp:
            output = str(Path(tmp) / "sources.json")
            with patch.object(collector, "_parse_feed", side_effect=fake_feed):
                rows = collector.collect("trending_topics", output)

        self.assertTrue(any("news.google.com/rss/search" in url for url in calls))
        self.assertTrue(rows)
        self.assertEqual(rows[0]["publisher_domain"], "publisher.example")

    def test_publisher_identity_normalizes_alias_domains(self):
        self.assertEqual(
            collector._publisher_key({
                "publisher_domain": "WWW.Example.COM.",
                "publisher": "Example",
                "url": "https://example.com/story",
            }),
            "example.com",
        )

    def test_publisher_identity_falls_back_to_article_host(self):
        self.assertEqual(
            collector._publisher_key({
                "publisher_domain": "",
                "publisher": "Publisher Name",
                "url": "https://www.publisher.example/article",
            }),
            "publisher.example",
        )

    def test_query_variants_have_a_hard_maximum_of_three(self):
        self.assertLessEqual(len(collector._query_variants("psychology")), 3)


if __name__ == "__main__":
    unittest.main()
