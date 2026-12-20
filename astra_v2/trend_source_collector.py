"""Fetch a small public RSS evidence pack for ASTRA current/trending Shorts.

No API key or paid service. RSS items are leads, not proof; generated scripts remain
review-only and must retain their source metadata for human verification.
"""
from __future__ import annotations

import argparse
import json
import re
from html import unescape
from html.parser import HTMLParser
import urllib.error
import urllib.parse
import urllib.request
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

NEWS_URL = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
TRENDS_URL = "https://trends.google.com/trending/rss?geo=IN"
BING_NEWS_URL = "https://www.bing.com/news/search"
HEADERS = {"User-Agent": "ASTRA-RAYVAN-RSS-Reader/1.0 (+https://github.com/lokeshpuri9779-alt/media-utils)"}

# Bounded lane-specific query expansion improves coverage without weakening
# the independent-publisher or source-authored-summary requirements.
TOPIC_QUERY_VARIANTS = {
    "science_explained": ("science research discovery", "physics biology scientific study"),
    "india_gk": ("India history geography constitution", "Indian culture states rivers heritage"),
    "money_business": ("India business economics markets", "company earnings industry trade India"),
    "geography_gk": ("geography climate earth science", "world borders rivers oceans population"),
    "psychology": ("psychology behavioural science study", "cognition decision making social psychology research"),
    "what_if": ("physics engineering climate research", "scientific models hypothetical scenarios evidence"),
    "trending_topics": ("India trending topics latest news", "India viral topics current affairs"),
}

def _query_variants(direction: str) -> tuple[str, ...]:
    configured = TOPIC_QUERY_VARIANTS.get(direction, ())
    base = TOPIC_QUERIES.get(direction, "")
    values = (base, *configured) if base else configured
    result, seen = [], set()
    for value in values:
        clean = " ".join(str(value or "").split())
        if clean and clean.casefold() not in seen:
            seen.add(clean.casefold())
            result.append(clean)
    return tuple(result[:3])


TOPIC_QUERIES = {
    "science_explained": "science research discovery physics biology",
    "india_gk": "India history geography constitution culture facts",
    "money_business": "business economics markets companies India",
    "geography_gk": "geography climate earth borders oceans",
    "psychology": "psychology behavioural science research",
    "weird_facts": "verified science history unusual facts",
    "history_gk": "world history archaeology discovery",
    "world_gk": "world knowledge science culture civics",
    "myth_vs_fact": "fact check science history misconceptions",
    "tech_explained": "technology artificial intelligence engineering",
    "space_facts": "astronomy space science discovery",
    "nature_facts": "wildlife ecology nature research",
    "human_body": "human biology medical research health science",
    "inventions": "engineering inventions technology history",
    "mini_case_study": "business case study company innovation",
    "ranked_countdown": "science technology geography rankings data",
    "guess_the_number": "science statistics population geography data",
    "quick_quiz": "verified general knowledge science history geography facts",
    "what_if": "physics climate science engineering evidence research",
    "spot_the_lie": "science history fact check claims",
    "two_truths_one_lie": "science history verified facts",
    "current_news": "",
    "trending_topics": "",
}


def _publisher_key(item: dict) -> str:
    """Canonicalize publisher identity for cross-feed deduplication."""
    domain = str(item.get("publisher_domain") or "").strip().lower().rstrip(".")
    if not domain:
        domain = urllib.parse.urlsplit(str(item.get("url") or "")).hostname or ""
    domain = domain.lower().removeprefix("www.").rstrip(".")
    if domain:
        return domain
    publisher = str(item.get("publisher") or "").strip()
    return "".join(ch.lower() for ch in publisher if ch.isalnum())


def _source_error_label(exc: Exception) -> str:
    """Return a safe, compact public-source failure diagnostic."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTPError(status={exc.code})"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        return f"URLError(reason={type(reason).__name__})"
    return type(exc).__name__


def _fetch(url: str) -> bytes:
    """Fetch public RSS/article content with bounded transient-error retries."""
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.read(2_000_000)
        except urllib.error.HTTPError as exc:
            # Retry only transient throttling/server failures. Authentication,
            # policy and not-found responses are not made better by retrying.
            if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(min(0.5 * (attempt + 1), 1.0))
    raise RuntimeError("Public source fetch exhausted its retry budget")


def _tag(element, name: str) -> str:
    for child in element:
        if child.tag.rsplit("}", 1)[-1].lower() == name.lower():
            return (child.text or "").strip()
    return ""


def _parse_feed(url: str, limit: int = 10) -> list[dict]:
    root = ET.fromstring(_fetch(url))
    rows = []
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] not in {"item", "entry"}:
            continue
        title = _tag(item, "title")
        link = _tag(item, "link")
        if not link:
            for child in item:
                if child.tag.rsplit("}", 1)[-1].lower() == "link":
                    link = child.attrib.get("href", "")
                    break
        published = _tag(item, "pubDate") or _tag(item, "published") or _tag(item, "updated")
        source_node = next((child for child in item if child.tag.rsplit("}", 1)[-1].lower() == "source"), None)
        source = (source_node.text or "").strip() if source_node is not None else ""
        source_url = source_node.attrib.get("url", "") if source_node is not None else ""
        publisher_domain = urllib.parse.urlsplit(source_url).hostname or ""
        publisher_domain = publisher_domain.lower().removeprefix("www.")
        description = (_tag(item, "description") or _tag(item, "summary")
                       or _tag(item, "encoded"))
        try:
            dt = parsedate_to_datetime(published)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            published_iso = dt.astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError, OverflowError):
            published_iso = published
        parsed_link = urllib.parse.urlsplit(link)
        if (parsed_link.hostname or "").lower().removeprefix("www.") == "bing.com" and parsed_link.path == "/news/apiclick.aspx":
            destination = urllib.parse.parse_qs(parsed_link.query).get("url", [])
            if destination:
                target = urllib.parse.urlsplit(destination[0])
                if target.scheme in {"https", "http"} and target.netloc:
                    link = destination[0]
        if title and link:
            rows.append({
                "title": title,
                "url": link,
                "published": published_iso,
                "publisher": source or "RSS feed",
                "publisher_domain": publisher_domain,
                "summary": description[:500],
            })
        if len(rows) >= limit:
            break
    return rows




def _substantive_summary(summary: str, title: str = "") -> bool:
    """Reject headline-only RSS descriptions and publisher boilerplate."""
    clean = unescape(re.sub(r"<[^>]+>", " ", str(summary or "")))
    clean = " ".join(clean.split())
    lowered = clean.lower()
    boilerplate_markers = (
        "comprehensive up-to-date news coverage",
        "aggregated from sources all over the world",
        "google news",
        "news.google.com",
    )
    if any(marker in lowered for marker in boilerplate_markers):
        return False
    words = re.findall(r"[a-z0-9]+", lowered)
    title_words = set(re.findall(r"[a-z0-9]+", str(title or "").lower()))
    distinct_context = {word for word in words if len(word) > 2 and word not in title_words}
    return len(clean) >= 70 and len(words) >= 12 and len(distinct_context) >= 6


class _ArticleText(HTMLParser):
    """Extract publisher-provided descriptions and readable article paragraphs."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = []
        self.paragraphs = []
        self._paragraph = []
        self._in_paragraph = False
        self._blocked = 0

    def handle_starttag(self, tag, attrs):
        attrs = {str(k).lower(): str(v or "") for k, v in attrs}
        if tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"}:
            self._blocked += 1
        if tag == "meta":
            key = (attrs.get("name") or attrs.get("property") or "").lower()
            if key in {"description", "og:description", "twitter:description"}:
                value = " ".join(attrs.get("content", "").split())
                if value:
                    self.meta.append(value)
        if tag == "p" and not self._blocked:
            self._in_paragraph = True
            self._paragraph = []

    def handle_endtag(self, tag):
        if tag == "p" and self._in_paragraph:
            value = " ".join(" ".join(self._paragraph).split())
            if len(value) >= 55:
                self.paragraphs.append(value)
            self._paragraph = []
            self._in_paragraph = False
        if tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"}:
            self._blocked = max(0, self._blocked - 1)

    def handle_data(self, data):
        if self._in_paragraph and not self._blocked:
            clean = " ".join(str(data or "").split())
            if clean:
                self._paragraph.append(clean)


def _reader_summary_from_text(value: str) -> str:
    """Extract article paragraphs from Jina Reader's text/Markdown response."""
    text = str(value or "")
    marker = "Markdown Content:"
    if marker in text:
        text = text.split(marker, 1)[1]
    paragraphs = []
    for block in text.split("\n\n"):
        clean = " ".join(block.split())
        clean = re.sub(r"!\[[^]]*\]\([^)]*\)", " ", clean)
        clean = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", clean)
        clean = re.sub(r"^[#>*_ -]+", " ", clean)
        clean = " ".join(clean.split())
        if len(clean) >= 65 and not clean.lower().startswith(
                ("title:", "url source:", "warning:", "markdown content:")):
            paragraphs.append(clean)
        if len(paragraphs) >= 3:
            break
    return " ".join(paragraphs)[:500]


def _publisher_page_summary(url: str, title: str = "") -> str:
    """Recover source-authored context from publisher HTML or reader extraction.

    Direct publisher HTML is preferred. If hosted-runner egress blocks a page,
    the public Jina Reader endpoint is a text-only fallback for that same public
    URL. No generated summary is substituted for source text.
    """
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return ""
    request = urllib.request.Request(url, headers={
        **HEADERS, "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            content_type = str(response.headers.get("Content-Type", "")).lower()
            if "html" in content_type:
                raw = response.read(1_200_000)
                parser = _ArticleText()
                parser.feed(raw.decode("utf-8", errors="replace"))
                candidates = parser.meta + parser.paragraphs[:3]
                for value in candidates:
                    value = " ".join(value.split())
                    if _substantive_summary(value, title):
                        return value[:500]
    except Exception as exc:
        print(f"Direct publisher context unavailable: {_source_error_label(exc)}")
    # Reader fallback sends only the already-public article URL, never secrets
    # or private user data. It is bounded and optional; failures remain empty.
    try:
        reader = urllib.request.Request(
            "https://r.jina.ai/" + url,
            headers={"User-Agent": HEADERS["User-Agent"], "Accept": "text/plain"})
        with urllib.request.urlopen(reader, timeout=12) as response:
            extracted = _reader_summary_from_text(
                response.read(1_200_000).decode("utf-8", errors="replace"))
        if extracted and _substantive_summary(extracted, title):
            return extracted
    except Exception as exc:
        print(f"Reader publisher context unavailable: {_source_error_label(exc)}")
    return ""

def enrich_trends(trends: list[dict], max_topics: int = 4) -> list[dict]:
    """Attach bounded Google News RSS context to live trend items.

    RSS descriptions are source-provided leads, not verified facts. Keep the
    original Google Trends links and merge independent publisher records so
    the long-form renderer can preserve dates, summaries and provenance.
    """
    enriched = []
    for trend in trends or []:
        if not isinstance(trend, dict):
            continue
        item = dict(trend)
        item["news"] = list(item.get("news") or [])
        enriched.append(item)
    for item in enriched[:max(0, min(4, int(max_topics)))]:
        topic = str(item.get("title") or "").strip()
        if not topic:
            continue
        query = urllib.parse.urlencode({
            "q": topic, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"
        })
        fetched = []
        try:
            fetched = _parse_feed("https://news.google.com/rss/search?" + query, 6)
        except Exception as exc:
            print(f"Skipping Google News trend context: {_source_error_label(exc)}")
        # Google News RSS frequently returns headlines without descriptions or
        # is unavailable to hosted runners. Bing's public RSS search includes
        # publisher snippets; treat those snippets as leads and retain source
        # identity/date/URL rather than inventing narration.
        # One Google News snippet is not enough for the long-form gate.
        # Supplement partial coverage with Bing RSS until we have two distinct
        # publisher summaries; page scraping remains a later, optional fallback.
        summary_publishers = {
            str(row.get("publisher_domain") or row.get("publisher") or "").lower()
            for row in fetched
            if len(str(row.get("summary") or "").strip()) >= 55
        }
        google_count = len(fetched)
        google_summary_count = len(summary_publishers)
        bing_count = 0
        if len(summary_publishers) < 2:
            bing_query = urllib.parse.urlencode({
                "q": topic, "format": "rss", "setmkt": "en-IN", "setlang": "en-IN"
            })
            try:
                bing = _parse_feed(BING_NEWS_URL + "?" + bing_query, 8)
                bing_count = len(bing)
                fetched.extend(row for row in bing if len(str(row.get("summary") or "").strip()) >= 55)
            except Exception as exc:
                print(f"Skipping Bing News trend context: {_source_error_label(exc)}")
        seen = {str(x.get("url") or "") for x in item["news"] if isinstance(x, dict)}
        for source in fetched:
            if source.get("url") in seen:
                continue
            seen.add(source.get("url"))
            item["news"].append({
                "title": source.get("title", ""),
                "url": source.get("url", ""),
                "source": source.get("publisher", ""),
                "publisher_domain": source.get("publisher_domain", ""),
                "published": source.get("published", ""),
                "summary": source.get("summary", ""),
            })
        # RSS may expose several independent headlines but omit descriptions.
        # Probe up to four distinct publishers so one blocked publisher does not
        # prevent the topic from obtaining two independent source summaries.
        probed_publishers = set()
        probed = 0
        page_summary_successes = 0
        for source in item["news"]:
            if not isinstance(source, dict):
                continue
            publisher = _publisher_key({
                "publisher_domain": source.get("publisher_domain") or "",
                "publisher": source.get("source") or source.get("publisher") or "",
                "url": source.get("url") or "",
            })
            if not publisher or publisher in probed_publishers:
                continue
            probed_publishers.add(publisher)
            if len(str(source.get("summary") or "").strip()) < 55:
                extracted = _publisher_page_summary(str(source.get("url") or ""), str(source.get("title") or topic))
                if extracted:
                    source["summary"] = extracted
                    page_summary_successes += 1
            probed += 1
            if probed >= 4:
                break
        final_summary_publishers = {
            str(row.get("publisher_domain") or row.get("source") or "").lower()
            for row in item["news"]
            if isinstance(row, dict)
            and len(str(row.get("summary") or "").strip()) >= 55
            and str(row.get("publisher_domain") or row.get("source") or "").strip()
        }
        print("ASTRA_LONGFORM_SOURCE_ENRICHMENT=" + json.dumps({
            "topic": topic[:120],
            "google_feed_items": google_count,
            "google_summary_publishers": google_summary_count,
            "bing_feed_items": bing_count,
            "publisher_pages_probed": probed,
            "publisher_page_summaries_recovered": page_summary_successes,
            "final_distinct_summary_publishers": len(final_summary_publishers),
            "two_publisher_summary_gate_met": len(final_summary_publishers) >= 2,
        }, sort_keys=True))
    return enriched


def collect(direction: str, output: str) -> list[dict]:
    if direction not in TOPIC_QUERIES:
        raise ValueError("Unsupported sourced direction")
    if direction == "current_news":
        sources = _parse_feed(NEWS_URL, 20)
    elif direction == "trending_topics":
        trends = _parse_feed(TRENDS_URL, 12)
        sources = list(trends)
        queries = [trend["title"] for trend in trends[:5]]
        for query_text in queries:
            query = urllib.parse.urlencode({"q": query_text, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
            url = "https://news.google.com/rss/search?" + query
            try:
                sources.extend(_parse_feed(url, 4))
            except Exception as exc:  # Keep other independently retrieved feeds usable.
                print(f"Skipping one trend news lookup: {type(exc).__name__}")
    else:
        sources = []
        for query_text in _query_variants(direction):
            query = urllib.parse.urlencode({
                "q": query_text, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"
            })
            try:
                sources.extend(_parse_feed(
                    "https://news.google.com/rss/search?" + query, 12))
            except Exception as exc:
                print(f"Skipping Google News RSS variant: {_source_error_label(exc)}")
    # Supplement Google RSS with Bing's public RSS search before probing publisher
    # pages. Hosted runners can be throttled by publisher sites or have the text
    # reader blocked; Bing snippets are still source-provided leads and must pass
    # the same substantive-summary and distinct-publisher gates below.
    bing_queries = _query_variants(direction) or ({
        "current_news": ("India latest news",),
        "trending_topics": ("India trending topics latest news",),
    }.get(direction, (direction.replace("_", " "),)))
    bing_sources = []
    for query_text in bing_queries:
        bing_query = urllib.parse.urlencode({
            "q": query_text, "format": "rss", "setmkt": "en-IN", "setlang": "en-IN"
        })
        try:
            rows = _parse_feed(BING_NEWS_URL + "?" + bing_query, 12)
            bing_sources.extend(
                row for row in rows
                if len(str(row.get("summary") or "").strip()) >= 55
            )
        except Exception as exc:
            print(f"Skipping Bing RSS source variant: {_source_error_label(exc)}")
    sources.extend(bing_sources)
    print("ASTRA_BING_RSS_FALLBACK=" + json.dumps({
        "direction": direction,
        "query_variants": len(bing_queries),
        "items_with_snippets": len(bing_sources),
    }, sort_keys=True))

    # Deduplicate by canonical feed URL while preserving order.
    unique = []
    seen = set()
    for item in sources:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique.append(item)
    # Require distinct named publishers, not two URLs from one publisher or the
    # generic RSS-feed placeholder. RSS titles are leads, not evidence: recover
    # article-authored context before the source pack reaches story generation.
    independent = []
    seen_publishers = set()
    for item in unique:
        key = _publisher_key(item)
        if not key or key in {"rssfeed", "googletrends"} or key in seen_publishers:
            continue
        seen_publishers.add(key)
        independent.append(item)
    if len(independent) < 2:
        raise RuntimeError("RSS collection returned fewer than two distinct named publishers")

    enriched = []
    probed = 0
    for item in independent:
        summary = str(item.get("summary") or "")
        if not _substantive_summary(summary, item.get("title", "")) and probed < 12:
            probed += 1
            extracted = _publisher_page_summary(str(item.get("url") or ""), str(item.get("title") or ""))
            if _substantive_summary(extracted, item.get("title", "")):
                item = dict(item)
                item["summary"] = extracted
        if _substantive_summary(item.get("summary", ""), item.get("title", "")):
            enriched.append(item)

    if len(enriched) < 2:
        raise RuntimeError(
            "RSS collection could not recover two substantive article summaries "
            "from distinct publishers; refusing headline-only factual source pack"
        )
    unique = enriched[:12]
    payload = {
        "direction": direction,
        "region": "IN",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "sources": unique[:20],
        "warning": "RSS headlines are leads, not independently verified facts. Human review required.",
    }
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload["sources"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"direction": direction, "source_count": len(payload["sources"]),
                      "retrieved_at": payload["retrieved_at"]}, indent=2))
    return payload["sources"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direction", choices=sorted(TOPIC_QUERIES), required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    collect(args.direction, args.output)


if __name__ == "__main__":
    main()
