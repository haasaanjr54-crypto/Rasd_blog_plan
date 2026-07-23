# scrapers/base_scraper.py
# Base class that ALL scrapers inherit from
# Provides common functionality: HTTP client, error handling, relevance scoring

import logging
import time
import sys
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
import config

logger = logging.getLogger(__name__)


class Topic:
    """
    Standardized topic object.
    Every scraper returns Topic objects with the same fields.
    This makes it easy to combine topics from different sources.
    """

    def __init__(
        self,
        title: str,
        url: str,
        source: str,
        score: int = 0,
        timestamp: Optional[str] = None,
        description: str = "",
        tags: Optional[list] = None,
        author: str = "",
    ):
        self.title = title.strip()
        self.url = url.strip()
        self.source = source
        self.score = int(score) if score else 0
        self.timestamp = timestamp or datetime.now(timezone.utc).isoformat()
        self.description = description.strip() if description else ""
        self.tags = tags or []
        self.author = author

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "title": self.title,
            "url": self.url,
            "source": self.source,
            "score": self.score,
            "timestamp": self.timestamp,
            "description": self.description,
            "tags": self.tags,
            "author": self.author,
        }

    def __repr__(self):
        return f"Topic(source={self.source}, score={self.score}, title={self.title[:50]}...)"


class BaseScraper(ABC):
    """
    Abstract base class for all scrapers.
    
    Every scraper must implement:
      - source_name  (property)  -- unique name like "reddit"
      - scrape()     (method)    -- fetches topics
    
    Provides for free:
      - HTTP client with timeout
      - Error handling
      - Relevance filtering
      - Rate limiting between requests
    """

    def __init__(self):
        self.timeout = config.SCRAPER_TIMEOUT
        self.max_topics = config.MAX_TOPICS_PER_SOURCE
        self.headers = config.SCRAPER_HEADERS
        self.relevance_keywords = [kw.lower() for kw in config.RELEVANCE_KEYWORDS]

        # Stats tracking
        self.topics_found = 0
        self.errors_count = 0
        self.last_error = ""

    # ==================================================================
    # ABSTRACT METHODS — Every subclass MUST implement these
    # ==================================================================

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Return the unique name of this source (e.g., 'reddit')."""
        pass

    @abstractmethod
    def scrape(self) -> list[Topic]:
        """
        Fetch trending topics from the source.
        Returns a list of Topic objects.
        """
        pass

    # ==================================================================
    # SHARED HTTP METHODS — Used by all scrapers
    # ==================================================================

    def _get(
        self,
        url: str,
        params: Optional[dict] = None,
        extra_headers: Optional[dict] = None,
    ) -> Optional[httpx.Response]:
        """
        Perform a GET request with error handling.
        
        Returns:
            Response object if successful, None if failed
        """
        headers = self.headers.copy()
        if extra_headers:
            headers.update(extra_headers)

        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                response = client.get(url, params=params, headers=headers)
                
                if response.status_code == 200:
                    return response
                
                logger.warning(
                    f"[{self.source_name}] HTTP {response.status_code} from {url}"
                )
                self.errors_count += 1
                self.last_error = f"HTTP {response.status_code}"
                return None

        except httpx.TimeoutException:
            logger.warning(f"[{self.source_name}] Timeout ({self.timeout}s) for {url}")
            self.errors_count += 1
            self.last_error = "Timeout"
            return None

        except httpx.RequestError as e:
            logger.warning(f"[{self.source_name}] Network error for {url}: {e}")
            self.errors_count += 1
            self.last_error = f"Network: {str(e)[:100]}"
            return None

        except Exception as e:
            logger.error(f"[{self.source_name}] Unexpected error for {url}: {e}")
            self.errors_count += 1
            self.last_error = f"Error: {str(e)[:100]}"
            return None

    def _get_json(
        self,
        url: str,
        params: Optional[dict] = None,
        extra_headers: Optional[dict] = None,
    ) -> Optional[dict]:
        """
        Perform a GET request and parse JSON response.
        
        Returns:
            Parsed JSON dict if successful, None if failed
        """
        response = self._get(url, params=params, extra_headers=extra_headers)
        if response is None:
            return None

        try:
            return response.json()
        except ValueError as e:
            logger.warning(f"[{self.source_name}] Invalid JSON response: {e}")
            self.errors_count += 1
            return None

    def _sleep_between_requests(self, seconds: float = 1.0):
        """
        Small delay between requests to avoid rate limiting.
        Be a good citizen — don't hammer APIs!
        """
        time.sleep(seconds)

    # ==================================================================
    # FILTERING & RELEVANCE — Shared logic
    # ==================================================================

    def is_relevant(self, text: str) -> bool:
        """
        Check if text contains any relevance keywords.
        Used to filter out unrelated topics.
        
        Args:
            text: Title + description combined
        
        Returns:
            True if at least one keyword matches
        """
        if not text:
            return False

        text_lower = text.lower()
        for keyword in self.relevance_keywords:
            if keyword in text_lower:
                return True
        return False

    def calculate_relevance_score(self, text: str) -> float:
        """
        Calculate how relevant the text is (0.0 to 1.0).
        Based on how many keywords match.
        
        Returns:
            Score between 0.0 (not relevant) and 1.0 (highly relevant)
        """
        if not text:
            return 0.0

        text_lower = text.lower()
        matches = sum(1 for kw in self.relevance_keywords if kw in text_lower)
        
        # Normalize: 5+ matches = perfect score
        return min(matches / 5.0, 1.0)

    def filter_topics(self, topics: list[Topic]) -> list[Topic]:
        """
        Filter topics for relevance and validity.
        
        Rules:
          1. Must have a title (min 10 chars)
          2. Must have a URL
          3. Title or description must contain relevance keywords
        """
        filtered = []
        for topic in topics:
            # Skip if too short
            if not topic.title or len(topic.title) < 10:
                continue
            
            # Skip if no URL
            if not topic.url:
                continue
            
            # Skip if not relevant
            combined_text = f"{topic.title} {topic.description}"
            if not self.is_relevant(combined_text):
                continue
            
            filtered.append(topic)
        
        return filtered

    # ==================================================================
    # SAFE SCRAPING WRAPPER — Main entry point
    # ==================================================================

    def safe_scrape(self) -> list[Topic]:
        """
        Safe wrapper around scrape() that:
        - Handles all exceptions
        - Filters results for relevance
        - Limits to max_topics
        - Logs progress
        
        This is what external code should call, NOT scrape() directly.
        """
        start_time = time.time()
        logger.info(f"[{self.source_name}] Starting scrape...")

        try:
            # Call the subclass implementation
            raw_topics = self.scrape()
            
            if not raw_topics:
                logger.warning(f"[{self.source_name}] No topics returned")
                return []
            
            logger.info(f"[{self.source_name}] Got {len(raw_topics)} raw topics")
            
            # Filter for relevance
            filtered = self.filter_topics(raw_topics)
            logger.info(f"[{self.source_name}] {len(filtered)} topics after filtering")
            
            # Limit to max
            limited = filtered[:self.max_topics]
            
            elapsed = time.time() - start_time
            self.topics_found = len(limited)
            
            logger.info(
                f"[{self.source_name}] ✓ Done — {len(limited)} topics "
                f"in {elapsed:.1f}s"
            )
            
            return limited

        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(
                f"[{self.source_name}] ✗ Scrape failed after {elapsed:.1f}s: {e}"
            )
            self.errors_count += 1
            self.last_error = str(e)[:200]
            return []

    def get_stats(self) -> dict:
        """Return scraper statistics."""
        return {
            "source": self.source_name,
            "topics_found": self.topics_found,
            "errors": self.errors_count,
            "last_error": self.last_error,
        }