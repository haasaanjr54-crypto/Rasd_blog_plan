# scrapers/__init__.py
from .base_scraper import BaseScraper, Topic
from .reddit_scraper import RedditScraper
from .hackernews_scraper import HackerNewsScraper
from .devto_scraper import DevToScraper
from .github_scraper import GitHubScraper
from .google_news_scraper import GoogleNewsScraper
from .medium_scraper import MediumScraper

__all__ = [
    "BaseScraper",
    "Topic",
    "RedditScraper",
    "HackerNewsScraper",
    "DevToScraper",
    "GitHubScraper",
    "GoogleNewsScraper",
    "MediumScraper",
]