# scrapers/devto_scraper.py
# Scrape trending articles from Dev.to
# 
# Uses Dev.to's public REST API:
#   https://developers.forem.com/api/v1
# 
# Endpoints:
#   GET /api/articles?tag=ai&top=7   (top articles for tag, past N days)
#   GET /api/articles?state=rising    (rising articles)
#   GET /api/articles?state=fresh     (newest articles)
# 
# No auth required for public data. Rate limit: 5/sec (generous).

import logging
import sys
from typing import Optional
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class DevToScraper(BaseScraper):
    """
    Scrape trending articles from Dev.to.
    
    Dev.to is a developer community — quality is high, spam is low.
    Perfect for tech/AI content discovery.
    """

    @property
    def source_name(self) -> str:
        return "devto"

    def __init__(self):
        super().__init__()
        devto_config = config.SCRAPER_SOURCES.get("devto", {})
        self.base_url = devto_config.get("base_url", "https://dev.to/api")
        self.tags = devto_config.get("tags", ["ai", "machinelearning"])
        self.top_days = devto_config.get("top_days", 7)

    def scrape(self) -> list[Topic]:
        """
        Fetch trending articles across multiple tags.
        """
        all_topics = []
        articles_per_tag = 15   # fetch extra so filtering leaves good ones

        for tag in self.tags:
            logger.info(f"[devto] Fetching top articles for tag '{tag}'...")
            topics = self._fetch_top_articles(tag, articles_per_tag)

            if topics:
                logger.info(f"[devto] ✓ Got {len(topics)} articles for '{tag}'")
                all_topics.extend(topics)
            else:
                logger.warning(f"[devto] ✗ No articles for '{tag}'")

            # Small delay between requests
            self._sleep_between_requests(0.5)

        return all_topics

    def _fetch_top_articles(self, tag: str, limit: int) -> list[Topic]:
        """
        Fetch top articles for a specific tag.
        
        Dev.to API: /api/articles?tag=TAG&top=DAYS&per_page=LIMIT
        - tag: filter by tag name
        - top: articles from past N days (sorted by reactions)
        - per_page: how many to return
        """
        url = f"{self.base_url}/articles"
        params = {
            "tag": tag,
            "top": self.top_days,       # top articles from past N days
            "per_page": limit,
        }

        data = self._get_json(url, params=params)

        if not data or not isinstance(data, list):
            return []

        topics = []
        for article in data:
            topic = self._parse_article(article, tag)
            if topic:
                topics.append(topic)

        return topics

    def _parse_article(self, article: dict, tag: str) -> Optional[Topic]:
        """
        Parse a Dev.to article into a Topic.
        
        Article structure:
          {
            "id": 12345,
            "title": "Article Title",
            "url": "https://dev.to/user/article-slug",
            "description": "Brief summary...",
            "published_at": "2025-01-01T12:00:00Z",
            "positive_reactions_count": 245,
            "comments_count": 15,
            "reading_time_minutes": 5,
            "tag_list": ["ai", "python", "tutorial"],
            "user": { "name": "author_name", "username": "user" },
          }
        """
        try:
            title = article.get("title", "").strip()
            if not title:
                return None

            url = article.get("url", "").strip()
            if not url:
                return None

            # Score based on reactions + comments
            reactions = article.get("positive_reactions_count", 0) or 0
            comments = article.get("comments_count", 0) or 0
            combined_score = reactions + (comments * 2)

            # Timestamp
            timestamp = article.get(
                "published_at",
                datetime.now(timezone.utc).isoformat()
            )

            # Description
            description = article.get("description", "").strip()[:300]

            # Tags
            tag_list = article.get("tag_list", [])
            if isinstance(tag_list, str):
                tag_list = [t.strip() for t in tag_list.split(",")]
            tags = ["devto"] + tag_list[:5]

            # Author
            user = article.get("user", {})
            author = user.get("name") or user.get("username", "unknown")

            return Topic(
                title=title,
                url=url,
                source=f"devto/{tag}",
                score=combined_score,
                timestamp=timestamp,
                description=description,
                tags=tags,
                author=author,
            )

        except Exception as e:
            logger.debug(f"[devto] Failed to parse article: {e}")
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
    print("   DEV.TO SCRAPER — TEST RUN")
    print("=" * 70)

    scraper = DevToScraper()

    print(f"\nConfiguration:")
    print(f"   Base URL   : {scraper.base_url}")
    print(f"   Tags       : {', '.join(scraper.tags)}")
    print(f"   Time range : past {scraper.top_days} days")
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