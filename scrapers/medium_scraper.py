# scrapers/medium_scraper.py
# Scrape trending articles from Medium via RSS feeds
# 
# Medium RSS format:
#   https://medium.com/feed/tag/artificial-intelligence
#   https://medium.com/feed/tag/machine-learning
# 
# Free, no auth. Returns latest articles for a tag.

import logging
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class MediumScraper(BaseScraper):
    """
    Scrape trending articles from Medium via tag RSS feeds.
    
    Medium has excellent tech content but no official API.
    RSS feeds give us the latest articles per tag.
    """

    @property
    def source_name(self) -> str:
        return "medium"

    def __init__(self):
        super().__init__()
        medium_config = config.SCRAPER_SOURCES.get("medium", {})
        self.base_url = medium_config.get("base_url", "https://medium.com/feed/tag")
        self.tags = medium_config.get("tags", ["artificial-intelligence"])

    def scrape(self) -> list[Topic]:
        """Fetch RSS feeds for all configured tags."""
        all_topics = []
        
        for tag in self.tags:
            logger.info(f"[medium] Fetching feed for tag '{tag}'...")
            topics = self._fetch_tag(tag)
            
            if topics:
                logger.info(f"[medium] ✓ Got {len(topics)} articles for '{tag}'")
                all_topics.extend(topics)
            else:
                logger.warning(f"[medium] ✗ No articles for '{tag}'")
            
            self._sleep_between_requests(1.0)
        
        return all_topics

    def _fetch_tag(self, tag: str) -> list[Topic]:
        """
        Fetch Medium RSS feed for a specific tag.
        
        URL: https://medium.com/feed/tag/TAG-NAME
        """
        url = f"{self.base_url}/{tag}"
        
        response = self._get(url)
        if not response:
            return []
        
        return self._parse_rss(response.text, tag)

    def _parse_rss(self, xml_text: str, tag: str) -> list[Topic]:
        """
        Parse Medium RSS 2.0 format.
        
        Structure:
          <rss>
            <channel>
              <item>
                <title>Article Title</title>
                <link>https://medium.com/@author/article-slug</link>
                <pubDate>Mon, 01 Jan 2025 12:00:00 GMT</pubDate>
                <dc:creator>Author Name</dc:creator>
                <content:encoded>HTML content...</content:encoded>
                <category>tag1</category>
                <category>tag2</category>
              </item>
            </channel>
          </rss>
        """
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            logger.warning(f"[medium] XML parse error for tag '{tag}': {e}")
            return []
        
        # Medium uses namespaces for dc:creator and content:encoded
        namespaces = {
            "dc": "http://purl.org/dc/elements/1.1/",
            "content": "http://purl.org/rss/1.0/modules/content/",
        }
        
        items = root.findall(".//item")
        
        if not items:
            return []
        
        topics = []
        for i, item in enumerate(items):
            topic = self._parse_item(item, tag, namespaces, position=i)
            if topic:
                topics.append(topic)
        
        return topics

    def _parse_item(self, item, tag: str, namespaces: dict, position: int) -> Optional[Topic]:
        """Parse a single Medium RSS item into a Topic."""
        try:
            # Title
            title_elem = item.find("title")
            if title_elem is None or not title_elem.text:
                return None
            title = title_elem.text.strip()
            
            # Link
            link_elem = item.find("link")
            url = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
            
            if not title or not url:
                return None
            
            # Publication date
            pub_date_elem = item.find("pubDate")
            timestamp = datetime.now(timezone.utc).isoformat()
            if pub_date_elem is not None and pub_date_elem.text:
                timestamp = self._parse_pub_date(pub_date_elem.text)
            
            # Author (dc:creator namespace)
            author = "unknown"
            author_elem = item.find("dc:creator", namespaces)
            if author_elem is not None and author_elem.text:
                author = author_elem.text.strip()
            
            # Description from content:encoded (strip HTML)
            description = ""
            content_elem = item.find("content:encoded", namespaces)
            if content_elem is not None and content_elem.text:
                description = self._strip_html(content_elem.text)[:300]
            
            # If no content, try regular description
            if not description:
                desc_elem = item.find("description")
                if desc_elem is not None and desc_elem.text:
                    description = self._strip_html(desc_elem.text)[:300]
            
            # Categories (Medium tags)
            categories = []
            for cat in item.findall("category"):
                if cat.text:
                    categories.append(cat.text.strip())
            
            # Score: position-based (RSS has no like count)
            # Medium's RSS is ordered by recency, so first = newest
            score = max(80 - (position * 3), 10)
            
            tags = ["medium", tag] + categories[:5]
            
            return Topic(
                title=title,
                url=url,
                source=f"medium/{tag}",
                score=score,
                timestamp=timestamp,
                description=description,
                tags=tags,
                author=author,
            )
        
        except Exception as e:
            logger.debug(f"[medium] Failed to parse item: {e}")
            return None

    def _parse_pub_date(self, date_str: str) -> str:
        """Parse RFC 2822 date to ISO format."""
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(date_str)
            return dt.isoformat()
        except Exception:
            return datetime.now(timezone.utc).isoformat()

    def _strip_html(self, html: str) -> str:
        """Strip HTML tags and decode common entities."""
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
    print("   MEDIUM SCRAPER — TEST RUN")
    print("=" * 70)

    scraper = MediumScraper()

    print(f"\nConfiguration:")
    print(f"   Base URL   : {scraper.base_url}")
    print(f"   Tags       : {scraper.tags}")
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
        print(f"   👤 {topic.author}")
        print()

    print("=" * 70)
    print(f"Stats: {scraper.get_stats()}")
    print("=" * 70 + "\n")