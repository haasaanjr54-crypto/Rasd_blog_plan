# scrapers/reddit_scraper.py
# Reddit scraper using RSS feeds (the only free reliable method)
# 
# Key strategies:
# - Uses .rss endpoints (not .json which gets blocked)
# - Paces requests: 60 sec between subreddit fetches
# - Caches results for 24 hours (avoid re-fetching same data)
# - Rotates User-Agents
# - Exponential backoff on 429 errors

import hashlib
import json
import logging
import random
import sys
from typing import Optional
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class RedditScraper(BaseScraper):
    """
    Scrape Reddit via RSS feeds.
    
    Reddit RSS endpoints (free, no auth):
    - https://www.reddit.com/r/SUBREDDIT/.rss       (hot posts)
    - https://www.reddit.com/r/SUBREDDIT/new/.rss   (newest posts)
    - https://www.reddit.com/r/SUBREDDIT/top/.rss   (top posts)
    
    Rate limits are strict — we must pace requests carefully.
    """

    @property
    def source_name(self) -> str:
        return "reddit"

    # Realistic browser User-Agents (rotate to look human)
    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.2 Safari/605.1.15",
        
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) "
        "Gecko/20100101 Firefox/121.0",
        
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    ]

    # Timing constants (based on trial-and-error)
    MIN_DELAY_BETWEEN_REQUESTS = 60      # seconds — Reddit's magic number
    CACHE_DURATION_HOURS = 24            # how long to keep cached data
    MAX_BACKOFF_SECONDS = 300            # 5 min max wait on 429

    def __init__(self):
        super().__init__()
        reddit_config = config.SCRAPER_SOURCES.get("reddit", {})
        self.subreddits = reddit_config.get("subreddits", ["artificial"])
        self.sort = reddit_config.get("sort", "hot")

        # Cache directory
        self.cache_dir = Path(__file__).parent.parent / ".cache" / "reddit"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Track last request time (for pacing)
        self._last_request_time = 0.0

    # ==================================================================
    # RSS FEED URL BUILDING
    # ==================================================================

    def _build_rss_url(self, subreddit: str) -> str:
        """
        Build the RSS feed URL for a subreddit.
        
        - hot:   https://www.reddit.com/r/SUB/.rss
        - new:   https://www.reddit.com/r/SUB/new/.rss
        - top:   https://www.reddit.com/r/SUB/top/.rss
        """
        base = f"https://www.reddit.com/r/{subreddit}"
        
        if self.sort == "new":
            return f"{base}/new/.rss"
        elif self.sort == "top":
            return f"{base}/top/.rss?t=day"
        elif self.sort == "rising":
            return f"{base}/rising/.rss"
        else:
            return f"{base}/.rss"

    # ==================================================================
    # CACHING SYSTEM
    # ==================================================================

    def _get_cache_path(self, subreddit: str) -> Path:
        """Get the cache file path for a subreddit."""
        # Hash includes sort method so hot/new caches don't collide
        key = f"{subreddit}_{self.sort}"
        hash_id = hashlib.md5(key.encode()).hexdigest()[:12]
        return self.cache_dir / f"{subreddit}_{self.sort}_{hash_id}.json"

    def _load_from_cache(self, subreddit: str) -> Optional[list]:
        """
        Try to load cached results.
        Returns None if cache is missing or expired.
        """
        cache_path = self._get_cache_path(subreddit)
        
        if not cache_path.exists():
            return None
        
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            
            # Check if cache is still fresh
            cached_time = datetime.fromisoformat(cached["cached_at"])
            age = datetime.now(timezone.utc) - cached_time
            
            if age > timedelta(hours=self.CACHE_DURATION_HOURS):
                logger.debug(f"[reddit] Cache expired for r/{subreddit}")
                return None
            
            age_minutes = int(age.total_seconds() / 60)
            logger.info(
                f"[reddit] 📦 Using cache for r/{subreddit} (age: {age_minutes} min)"
            )
            return cached["items"]
        
        except Exception as e:
            logger.debug(f"[reddit] Cache read failed for r/{subreddit}: {e}")
            return None

    def _save_to_cache(self, subreddit: str, items: list[dict]):
        """Save results to cache."""
        cache_path = self._get_cache_path(subreddit)
        
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({
                    "cached_at": datetime.now(timezone.utc).isoformat(),
                    "subreddit": subreddit,
                    "sort": self.sort,
                    "items": items,
                }, f, ensure_ascii=False, indent=2)
            
            logger.debug(f"[reddit] 💾 Cached {len(items)} items for r/{subreddit}")
        
        except Exception as e:
            logger.warning(f"[reddit] Failed to cache r/{subreddit}: {e}")

    # ==================================================================
    # REQUEST PACING (the critical part!)
    # ==================================================================

    def _wait_for_next_request(self):
        """
        Enforce minimum delay between requests.
        This is what stops us hitting Reddit's 429 wall.
        """
        elapsed = time.time() - self._last_request_time
        needed_wait = self.MIN_DELAY_BETWEEN_REQUESTS - elapsed
        
        if needed_wait > 0:
            # Add small random jitter to look less bot-like
            jitter = random.uniform(0, 3)
            wait_time = needed_wait + jitter
            
            logger.info(
                f"[reddit] ⏳ Pacing: waiting {wait_time:.1f}s before next request..."
            )
            time.sleep(wait_time)

    def _get_browser_headers(self) -> dict:
        """Build realistic browser headers with rotated User-Agent."""
        return {
            "User-Agent": random.choice(self.USER_AGENTS),
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "DNT": "1",
        }

    # ==================================================================
    # RSS FETCHING WITH BACKOFF
    # ==================================================================

    def _fetch_rss(self, url: str, subreddit: str) -> Optional[str]:
        """
        Fetch RSS with exponential backoff on 429.
        Returns the raw XML string, or None on failure.
        """
        max_attempts = 3
        backoff = 60  # start with 60 sec

        for attempt in range(max_attempts):
            # Enforce pacing before EVERY request
            self._wait_for_next_request()
            
            response = self._get(url, extra_headers=self._get_browser_headers())
            self._last_request_time = time.time()
            
            if response is not None and response.status_code == 200:
                return response.text
            
            # Check for rate limit (429)
            if self.last_error == "HTTP 429":
                if attempt < max_attempts - 1:
                    logger.warning(
                        f"[reddit] ⚠️  429 rate limit — backing off {backoff}s "
                        f"(attempt {attempt + 1}/{max_attempts})"
                    )
                    time.sleep(backoff)
                    backoff = min(backoff * 2, self.MAX_BACKOFF_SECONDS)
                    continue
            
            # Other error — don't retry
            logger.warning(f"[reddit] Failed to fetch r/{subreddit}: {self.last_error}")
            return None
        
        logger.error(f"[reddit] Gave up on r/{subreddit} after {max_attempts} attempts")
        return None

    # ==================================================================
    # RSS PARSING
    # ==================================================================

    def _parse_rss(self, xml_text: str, subreddit: str) -> list[dict]:
        """
        Parse Reddit RSS XML into item dictionaries.
        
        Reddit RSS is Atom format:
          <feed>
            <entry>
              <title>Post Title</title>
              <link href="..."/>
              <updated>2025-01-01T12:00:00Z</updated>
              <author><name>/u/username</name></author>
              <content>HTML content</content>
            </entry>
          </feed>
        """
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            logger.warning(f"[reddit] XML parse error for r/{subreddit}: {e}")
            return []

        # Atom namespace
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = []

        for entry in root.findall("atom:entry", ns):
            try:
                # Title
                title_elem = entry.find("atom:title", ns)
                title = title_elem.text if title_elem is not None else ""

                # Link
                link_elem = entry.find("atom:link", ns)
                url = link_elem.get("href") if link_elem is not None else ""

                # Timestamp
                updated_elem = entry.find("atom:updated", ns)
                timestamp = (
                    updated_elem.text if updated_elem is not None
                    else datetime.now(timezone.utc).isoformat()
                )

                # Author
                author_elem = entry.find("atom:author/atom:name", ns)
                author = author_elem.text if author_elem is not None else "unknown"

                # Content (HTML — we don't parse it fully, just check for text)
                content_elem = entry.find("atom:content", ns)
                content_html = content_elem.text if content_elem is not None else ""
                
                # Strip basic HTML tags for description
                description = self._strip_html(content_html)[:300]

                if title:
                    items.append({
                        "title": title,
                        "url": url,
                        "timestamp": timestamp,
                        "author": author,
                        "description": description,
                    })

            except Exception as e:
                logger.debug(f"[reddit] Skipped malformed entry: {e}")
                continue

        return items

    def _strip_html(self, html: str) -> str:
        """Simple HTML tag stripper (no external deps)."""
        if not html:
            return ""
        
        import re
        # Remove tags
        text = re.sub(r"<[^>]+>", " ", html)
        # Decode common HTML entities
        text = text.replace("&amp;", "&").replace("&lt;", "<")
        text = text.replace("&gt;", ">").replace("&quot;", '"')
        text = text.replace("&#39;", "'").replace("&nbsp;", " ")
        # Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()
        return text

    # ==================================================================
    # MAIN SCRAPE METHOD
    # ==================================================================

    def scrape(self) -> list[Topic]:
        """Fetch trending posts from all configured subreddits."""
        all_topics = []
        
        # Estimate total time so user knows what to expect
        est_time = len(self.subreddits) * self.MIN_DELAY_BETWEEN_REQUESTS
        logger.info(
            f"[reddit] 🕐 Scraping {len(self.subreddits)} subreddits "
            f"(cached ones are instant; fresh fetches take ~{est_time}s total)"
        )

        for subreddit in self.subreddits:
            topics = self._scrape_subreddit(subreddit)
            
            if topics:
                logger.info(f"[reddit] ✓ Got {len(topics)} items from r/{subreddit}")
                all_topics.extend(topics)
            else:
                logger.warning(f"[reddit] ✗ No items from r/{subreddit}")

        return all_topics

    def _scrape_subreddit(self, subreddit: str) -> list[Topic]:
        """
        Fetch posts from one subreddit.
        Uses cache if available and fresh.
        """
        # Try cache first
        cached_items = self._load_from_cache(subreddit)
        
        if cached_items is not None:
            # Cache hit! No API request needed.
            return self._items_to_topics(cached_items, subreddit)
        
        # Cache miss — fetch fresh from Reddit
        logger.info(f"[reddit] 🌐 Fetching fresh RSS for r/{subreddit}...")
        url = self._build_rss_url(subreddit)
        xml_text = self._fetch_rss(url, subreddit)
        
        if not xml_text:
            return []
        
        # Parse RSS
        items = self._parse_rss(xml_text, subreddit)
        
        if not items:
            logger.warning(f"[reddit] Empty RSS for r/{subreddit}")
            return []
        
        # Save to cache for next time
        self._save_to_cache(subreddit, items)
        
        return self._items_to_topics(items, subreddit)

    def _items_to_topics(self, items: list[dict], subreddit: str) -> list[Topic]:
        """Convert parsed RSS items to Topic objects."""
        topics = []
        
        for item in items:
            try:
                # RSS doesn't give us upvote counts
                # We use position in feed as a proxy for popularity
                # First item = highest score, decreasing linearly
                position = len(topics)
                score = max(100 - (position * 5), 10)
                
                topic = Topic(
                    title=item["title"],
                    url=item["url"],
                    source=f"reddit/r/{subreddit}",
                    score=score,
                    timestamp=item["timestamp"],
                    description=item.get("description", ""),
                    tags=[subreddit, "reddit"],
                    author=item.get("author", "unknown"),
                )
                topics.append(topic)
            except Exception as e:
                logger.debug(f"[reddit] Skipped item: {e}")
                continue
        
        return topics

    # ==================================================================
    # UTILITY: Clear cache manually
    # ==================================================================

    def clear_cache(self):
        """Delete all cached files (forces fresh fetch next time)."""
        count = 0
        for cache_file in self.cache_dir.glob("*.json"):
            cache_file.unlink()
            count += 1
        logger.info(f"[reddit] 🗑️  Cleared {count} cache files")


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
    print("   REDDIT SCRAPER (RSS + Caching) — TEST RUN")
    print("=" * 70)

    scraper = RedditScraper()

    print(f"\nConfiguration:")
    print(f"   Subreddits    : {', '.join(scraper.subreddits)}")
    print(f"   Sort by       : {scraper.sort}")
    print(f"   Max topics    : {scraper.max_topics}")
    print(f"   Cache dir     : {scraper.cache_dir}")
    print(f"   Cache TTL     : {scraper.CACHE_DURATION_HOURS} hours")
    print(f"   Pace delay    : {scraper.MIN_DELAY_BETWEEN_REQUESTS}s between requests")

    # Check cache status
    cache_files = list(scraper.cache_dir.glob("*.json"))
    print(f"   Cache files   : {len(cache_files)}")

    print(f"\n💡 TIP: First run takes ~{len(scraper.subreddits) * 60}s (fresh fetch)")
    print(f"   Second run is instant (cached for 24h)\n")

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