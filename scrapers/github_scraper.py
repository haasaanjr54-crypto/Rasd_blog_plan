# scrapers/github_scraper.py
# Scrape trending repositories from GitHub
# 
# GitHub doesn't have an official API for trending, so we scrape the HTML page:
#   https://github.com/trending
#   https://github.com/trending/python?since=weekly
#   https://github.com/trending/javascript?since=daily
# 
# Uses BeautifulSoup for HTML parsing (already installed via requirements.txt)

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import BaseScraper, Topic

logger = logging.getLogger(__name__)


class GitHubScraper(BaseScraper):
    """
    Scrape trending repositories from GitHub.
    
    GitHub's trending page shows the fastest-growing repos.
    Great signal for emerging tech, AI tools, and libraries.
    """

    @property
    def source_name(self) -> str:
        return "github"

    def __init__(self):
        super().__init__()
        gh_config = config.SCRAPER_SOURCES.get("github", {})
        self.base_url = gh_config.get("base_url", "https://github.com/trending")
        self.languages = gh_config.get("languages", ["python", "javascript", ""])
        self.since = gh_config.get("since", "weekly")

    def scrape(self) -> list[Topic]:
        """Fetch trending repos across multiple languages."""
        all_topics = []

        for language in self.languages:
            lang_display = language if language else "all languages"
            logger.info(f"[github] Fetching trending for {lang_display}...")
            
            topics = self._scrape_language(language)
            
            if topics:
                logger.info(f"[github] ✓ Got {len(topics)} repos for {lang_display}")
                all_topics.extend(topics)
            else:
                logger.warning(f"[github] ✗ No repos for {lang_display}")
            
            self._sleep_between_requests(1.0)

        return all_topics

    def _scrape_language(self, language: str) -> list[Topic]:
        """
        Scrape trending repos for one language.
        
        URL format:
          https://github.com/trending                     (all languages)
          https://github.com/trending/python?since=weekly (python, past week)
        """
        # Build URL
        if language:
            url = f"{self.base_url}/{language}"
        else:
            url = self.base_url
        
        params = {"since": self.since}

        # Fetch the HTML page
        response = self._get(url, params=params)
        if not response:
            return []

        # Parse HTML with BeautifulSoup
        try:
            soup = BeautifulSoup(response.text, "lxml")
        except Exception as e:
            logger.warning(f"[github] HTML parse error: {e}")
            return []

        # GitHub trending repos are in <article class="Box-row">
        repo_articles = soup.find_all("article", class_="Box-row")

        if not repo_articles:
            logger.warning("[github] No repo articles found on trending page")
            return []

        topics = []
        for article in repo_articles:
            topic = self._parse_repo(article, language)
            if topic:
                topics.append(topic)

        return topics

    def _parse_repo(self, article, language: str) -> Topic | None:
        """
        Parse a single repository article element into a Topic.
        
        Structure of GitHub trending repo:
          <article>
            <h2><a href="/owner/repo">owner / repo</a></h2>
            <p>Description here...</p>
            <span itemprop="programmingLanguage">Python</span>
            <a href="/owner/repo/stargazers">1,234</a> ★
            <span class="d-inline-block float-sm-right">
              1,234 stars this week
            </span>
          </article>
        """
        try:
            # ---- Repo name and URL ----
            h2 = article.find("h2")
            if not h2:
                return None
            
            link = h2.find("a")
            if not link:
                return None
            
            repo_path = link.get("href", "").strip()
            if not repo_path:
                return None
            
            url = f"https://github.com{repo_path}"
            
            # Format repo name: "owner / repo" → "owner/repo"
            repo_name = link.get_text(strip=True).replace(" ", "").replace("\n", "")
            
            # ---- Description ----
            description_elem = article.find("p", class_="col-9")
            description = ""
            if description_elem:
                description = description_elem.get_text(strip=True)[:300]
            
            # ---- Programming language ----
            lang_elem = article.find("span", {"itemprop": "programmingLanguage"})
            repo_language = lang_elem.get_text(strip=True) if lang_elem else ""
            
            # ---- Star count (total) ----
            total_stars = 0
            star_links = article.find_all("a", class_="Link--muted")
            for star_link in star_links:
                href = star_link.get("href", "")
                if "stargazers" in href:
                    star_text = star_link.get_text(strip=True)
                    total_stars = self._parse_number(star_text)
                    break
            
            # ---- Stars this period (daily/weekly/monthly) ----
            period_stars = 0
            period_elem = article.find("span", class_="d-inline-block float-sm-right")
            if period_elem:
                period_text = period_elem.get_text(strip=True)
                # Extract number from "1,234 stars this week"
                import re
                match = re.search(r"([\d,]+)", period_text)
                if match:
                    period_stars = self._parse_number(match.group(1))
            
            # Build title: "owner/repo — Description snippet"
            title = repo_name
            if description:
                # Add first sentence of description to title
                first_sentence = description.split(".")[0][:100]
                title = f"{repo_name} — {first_sentence}"
            
            # Score = period stars (recent momentum) + fraction of total stars
            score = period_stars + (total_stars // 100)
            
            # Tags
            tags = ["github", "trending"]
            if repo_language:
                tags.append(repo_language.lower())
            if language:
                tags.append(language)
            
            return Topic(
                title=title,
                url=url,
                source=f"github/{language or 'all'}",
                score=score,
                timestamp=datetime.now(timezone.utc).isoformat(),
                description=description,
                tags=tags,
                author=repo_name.split("/")[0] if "/" in repo_name else "",
            )

        except Exception as e:
            logger.debug(f"[github] Failed to parse repo: {e}")
            return None

    def _parse_number(self, text: str) -> int:
        """
        Convert star count strings to integers.
        '1,234' → 1234
        '1.2k'  → 1200
        '15k'   → 15000
        """
        if not text:
            return 0
        
        text = text.strip().replace(",", "").lower()
        
        try:
            if text.endswith("k"):
                return int(float(text[:-1]) * 1000)
            elif text.endswith("m"):
                return int(float(text[:-1]) * 1_000_000)
            else:
                return int(text)
        except ValueError:
            return 0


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
    print("   GITHUB TRENDING SCRAPER — TEST RUN")
    print("=" * 70)

    scraper = GitHubScraper()

    print(f"\nConfiguration:")
    print(f"   Base URL     : {scraper.base_url}")
    print(f"   Languages    : {[l or 'all' for l in scraper.languages]}")
    print(f"   Time period  : {scraper.since}")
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
        print(f"   🏷️  {', '.join(topic.tags[:5])}")
        print()

    print("=" * 70)
    print(f"Stats: {scraper.get_stats()}")
    print("=" * 70 + "\n")