# scrapers/hackernews_scraper.py
# Scrape top stories from Hacker News using the official API
# 
# Two APIs available:
# 1. Firebase API (raw data, needs 2 requests per story)
#    https://hacker-news.firebaseio.com/v0/topstories.json
# 2. Algolia Search API (faster, single request for many stories)
#    https://hn.algolia.com/api/v1/search?tags=front_page
#
# We use Algolia because it's 30x faster (1 request vs 30)

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class HackerNewsScraper(BaseScraper):
    """
    Scrape trending stories from Hacker News.
    
    Advantages:
    - Official public API — never blocks
    - No auth or API key needed
    - Fast (single request via Algolia)
    - Real vote counts for accurate ranking
    """

    @property
    def source_name(self) -> str:
        return "hackernews"

    def __init__(self):
        super().__init__()
        hn_config = config.SCRAPER_SOURCES.get("hackernews", {})
        self.api_url = hn_config.get("api_url", "https://hn.algolia.com/api/v1")
        self.num_stories = hn_config.get("num_stories", 30)

    def scrape(self) -> list[Topic]:
        """
        Fetch top stories from HN front page + trending AI/tech stories.
        """
        all_topics = []

        # Method 1: Get current front page stories
        logger.info("[hackernews] Fetching front page stories...")
        front_page_topics = self._fetch_front_page()
        if front_page_topics:
            logger.info(f"[hackernews] ✓ Got {len(front_page_topics)} front page stories")
            all_topics.extend(front_page_topics)

        # Method 2: Search for trending AI/tech keywords
        search_queries = ["AI", "artificial intelligence", "machine learning", "LLM"]
        for query in search_queries:
            logger.info(f"[hackernews] Searching for '{query}'...")
            search_topics = self._fetch_search(query)
            if search_topics:
                logger.info(f"[hackernews] ✓ Got {len(search_topics)} results for '{query}'")
                all_topics.extend(search_topics)
            
            # Small delay to be polite
            self._sleep_between_requests(0.5)

        return all_topics

    def _fetch_front_page(self) -> list[Topic]:
        """
        Fetch current HN front page using Algolia's search API.
        Filters by tags=front_page to get only front page stories.
        """
        url = f"{self.api_url}/search"
        params = {
            "tags": "front_page",
            "hitsPerPage": self.num_stories,
        }

        data = self._get_json(url, params=params)
        if not data:
            return []

        hits = data.get("hits", [])
        return self._parse_hits(hits, source_tag="front_page")

    def _fetch_search(self, query: str) -> list[Topic]:
        """
        Search HN for a specific term, sorted by relevance + votes.
        Uses the past week for freshness.
        """
        # Timestamp filter: past 7 days
        import time as time_module
        week_ago = int(time_module.time()) - (7 * 24 * 60 * 60)

        url = f"{self.api_url}/search"
        params = {
            "query": query,
            "tags": "story",       # only stories, no comments
            "numericFilters": f"created_at_i>{week_ago}",
            "hitsPerPage": 15,
        }

        data = self._get_json(url, params=params)
        if not data:
            return []

        hits = data.get("hits", [])
        return self._parse_hits(hits, source_tag=f"search:{query}")

    def _parse_hits(self, hits: list, source_tag: str) -> list[Topic]:
        """Parse Algolia search hits into Topic objects."""
        topics = []
        for hit in hits:
            topic = self._parse_hit(hit, source_tag)
            if topic:
                topics.append(topic)
        return topics

    def _parse_hit(self, hit: dict, source_tag: str) -> Optional[Topic]:
        """
        Parse a single Algolia hit into a Topic.
        
        HN hit structure:
          {
            "objectID": "39123456",
            "title": "Story title",
            "url": "https://external-site.com/...",
            "points": 245,
            "num_comments": 89,
            "author": "username",
            "created_at": "2025-01-01T12:00:00.000Z",
            "story_text": "text content if Ask HN or similar",
          }
        """
        try:
            title = hit.get("title") or hit.get("story_title", "")
            if not title:
                return None

            # URL — external link, or HN discussion page if no URL
            url = hit.get("url") or hit.get("story_url", "")
            object_id = hit.get("objectID", "")
            
            if not url and object_id:
                # Self-post or Ask HN — link to discussion
                url = f"https://news.ycombinator.com/item?id={object_id}"

            if not url:
                return None

            # Score = points + (comments as engagement signal)
            points = hit.get("points", 0) or 0
            num_comments = hit.get("num_comments", 0) or 0
            combined_score = points + (num_comments * 2)

            # Timestamp — already ISO format
            timestamp = hit.get("created_at", datetime.now(timezone.utc).isoformat())

            # Description from story_text if available
            description = ""
            story_text = hit.get("story_text", "")
            if story_text:
                # Strip HTML tags
                import re
                description = re.sub(r"<[^>]+>", " ", story_text)
                description = re.sub(r"\s+", " ", description).strip()[:300]

            author = hit.get("author", "unknown")

            return Topic(
                title=title,
                url=url,
                source=f"hackernews/{source_tag}",
                score=combined_score,
                timestamp=timestamp,
                description=description,
                tags=["hackernews", "hn"] + hit.get("_tags", [])[:3],
                author=author,
            )

        except Exception as e:
            logger.debug(f"[hackernews] Failed to parse hit: {e}")
            return None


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
    print("   HACKER NEWS SCRAPER — TEST RUN")
    print("=" * 70)

    scraper = HackerNewsScraper()

    print(f"\nConfiguration:")
    print(f"   API URL      : {scraper.api_url}")
    print(f"   Num stories  : {scraper.num_stories}")
    print(f"   Max topics   : {scraper.max_topics}")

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