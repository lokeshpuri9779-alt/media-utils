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
