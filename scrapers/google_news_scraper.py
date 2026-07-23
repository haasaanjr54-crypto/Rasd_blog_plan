# scrapers/google_news_scraper.py
# Scrape Google News via public RSS feeds
# 
# Google News RSS format:
#   https://news.google.com/rss/search?q=QUERY&hl=en-US&gl=US&ceid=US:en
#   https://news.google.com/rss/headlines/section/topic/TECHNOLOGY
# 
# Free, no auth, no rate limits (reasonable use).
# Returns titles + snippets + source URLs.

import logging
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class GoogleNewsScraper(BaseScraper):
    """
    Scrape trending news from Google News RSS.
    
    Great for getting mainstream news coverage of tech topics.
    Complements dev-focused sources (HN, Reddit) with business/mainstream angle.
    """

    @property
    def source_name(self) -> str:
        return "google_news"

    def __init__(self):
        super().__init__()
        gn_config = config.SCRAPER_SOURCES.get("google_news", {})
        self.base_url = gn_config.get("base_url", "https://news.google.com/rss/search")
        self.queries = gn_config.get("queries", ["artificial intelligence"])

    def scrape(self) -> list[Topic]:
        """Fetch news for each configured query."""
        all_topics = []
        
        for query in self.queries:
            logger.info(f"[google_news] Searching for '{query}'...")
            topics = self._fetch_query(query)
            
            if topics:
                logger.info(f"[google_news] ✓ Got {len(topics)} articles for '{query}'")
                all_topics.extend(topics)
            else:
                logger.warning(f"[google_news] ✗ No articles for '{query}'")
            
            self._sleep_between_requests(1.0)
        
        return all_topics

    def _fetch_query(self, query: str) -> list[Topic]:
        """
        Fetch RSS results for a search query.
        
        Google News RSS URL structure:
          /rss/search?q=QUERY&hl=en-US&gl=US&ceid=US:en
          - hl: interface language
          - gl: country
          - ceid: country:language
        """
        params = {
            "q": query,
            "hl": "en-US",
            "gl": "US",
            "ceid": "US:en",
        }
        
        response = self._get(self.base_url, params=params)
        if not response:
            return []
        
        return self._parse_rss(response.text, query)

    def _parse_rss(self, xml_text: str, query: str) -> list[Topic]:
        """
        Parse Google News RSS 2.0 format.
        
        Structure:
          <rss>
            <channel>
              <item>
                <title>Article Title - Source Name</title>
                <link>https://news.google.com/rss/articles/...</link>
                <pubDate>Mon, 01 Jan 2025 12:00:00 GMT</pubDate>
                <description>HTML with snippet + source</description>
                <source url="...">Source Name</source>
              </item>
            </channel>
          </rss>
        """
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            logger.warning(f"[google_news] XML parse error: {e}")
            return []
        
        # Find all <item> elements
        items = root.findall(".//item")
        
        if not items:
            return []
        
        topics = []
        # Assign decreasing scores by position (first = most relevant)
        for i, item in enumerate(items):
            topic = self._parse_item(item, query, position=i)
            if topic:
                topics.append(topic)
        
        return topics

    def _parse_item(self, item, query: str, position: int) -> Optional[Topic]:
        """Parse a single RSS <item> element into a Topic."""
        try:
            # Title (usually format: "Article Title - Source Name")
            title_elem = item.find("title")
            if title_elem is None or not title_elem.text:
                return None
            raw_title = title_elem.text.strip()
            
            # Split "Article - Source" if applicable
            if " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                title = parts[0].strip()
                source_name = parts[1].strip()
            else:
                title = raw_title
                source_name = ""
            
            # Link (Google's redirect URL, but works)
            link_elem = item.find("link")
            url = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
            
            if not title or not url:
                return None
            
            # Publication date
            pub_date_elem = item.find("pubDate")
            timestamp = datetime.now(timezone.utc).isoformat()
            if pub_date_elem is not None and pub_date_elem.text:
                timestamp = self._parse_pub_date(pub_date_elem.text)
            
            # Description (contains HTML snippet)
            desc_elem = item.find("description")
            description = ""
            if desc_elem is not None and desc_elem.text:
                description = self._strip_html(desc_elem.text)[:300]
            
            # Source (from <source> tag if present)
            source_elem = item.find("source")
            if source_elem is not None and source_elem.text:
                source_name = source_elem.text.strip()
            
            # Score: position-based (Google's ranking = relevance)
            # First item: 100, decreasing by 3 each position
            score = max(100 - (position * 3), 10)
            
            tags = ["google_news", "news"]
            if source_name:
                tags.append(source_name.lower())
            
            return Topic(
                title=title,
                url=url,
                source=f"google_news/{query[:20]}",
                score=score,
                timestamp=timestamp,
                description=description,
                tags=tags,
                author=source_name,
            )
        
        except Exception as e:
            logger.debug(f"[google_news] Failed to parse item: {e}")
            return None

    def _parse_pub_date(self, date_str: str) -> str:
        """
        Parse RFC 2822 date format to ISO format.
        'Mon, 01 Jan 2025 12:00:00 GMT' → '2025-01-01T12:00:00+00:00'
        """
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(date_str)
            return dt.isoformat()
        except Exception:
            return datetime.now(timezone.utc).isoformat()

    def _strip_html(self, html: str) -> str:
        """Strip HTML tags and decode entities."""
        if not html:
            return ""
        
        import re
        text = re.sub(r"<[^>]+>", " ", html)
        text = text.replace("&amp;", "&").replace("&lt;", "<")
        text = text.replace("&gt;", ">").replace("&quot;", '"')
        text = text.replace("&#39;", "'").replace("&nbsp;", " ")
        text = re.sub(r"\s+", " ", text).strip()
        return text


# ============================================================
# TEST
# ============================================================
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format=config.LOG_FORMAT,
        datefmt=config.LOG_DATE_FORMAT,
    )

    print("\n" + "=" * 70)
    print("   GOOGLE NEWS SCRAPER — TEST RUN")
    print("=" * 70)

    scraper = GoogleNewsScraper()

    print(f"\nConfiguration:")
    print(f"   Base URL   : {scraper.base_url}")
    print(f"   Queries    : {scraper.queries}")
    print(f"   Max topics : {scraper.max_topics}")

    print(f"\nStarting scrape...\n")
    topics = scraper.safe_scrape()

    print(f"\n" + "=" * 70)
    print(f"   RESULTS")
    print("=" * 70)
    print(f"\nFound {len(topics)} relevant topics:\n")

    for i, topic in enumerate(topics, 1):
        print(f"{i}. [{topic.source}] Score: {topic.score}")
        print(f"   📌 {topic.title[:80]}")
        print(f"   🔗 {topic.url[:80]}")
        if topic.description:
            print(f"   💬 {topic.description[:100]}...")
        print(f"   📰 {topic.author}")
        print()

    print("=" * 70)
    print(f"Stats: {scraper.get_stats()}")
    print("=" * 70 + "\n")