# ranker/trend_ranker.py
# Rank topics using multi-factor scoring
# 
# Scoring formula:
#   trend_score = (
#       0.30 * popularity_score    # normalized scraper score (upvotes/stars)
#     + 0.25 * recency_score       # time decay (newer = better)
#     + 0.25 * relevance_score     # keyword match strength
#     + 0.20 * cross_source_score  # bonus if appeared in multiple sources
#   )
# 
# All component scores are 0.0-1.0, so final score is also 0.0-1.0

import logging
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import Topic

logger = logging.getLogger(__name__)


class TrendRanker:
    """
    Rank topics using a weighted multi-factor scoring system.
    
    Component scores:
    - Popularity: Based on raw score from scraper (upvotes, stars, etc)
    - Recency: How recent the topic is (24 hrs = best, older = decays)
    - Relevance: How many AI/tech keywords appear in title/description
    - Cross-source: Bonus if topic appears in multiple sources (validation)
    """

    def __init__(self):
        # Load weights from config
        self.weights = config.RANKING_WEIGHTS
        self.top_n = config.TOP_N_TOPICS
        self.keywords = [kw.lower() for kw in config.RELEVANCE_KEYWORDS]

    def rank(self, topics: list[Topic]) -> list[Topic]:
        """
        Rank topics and return top N.
        
        Args:
            topics: Deduplicated list of topics from all scrapers
        
        Returns:
            Top N topics sorted by trend_score (highest first)
            Each topic will have new attributes:
              - trend_score (float 0-1)
              - rank (int, 1-based position)
        """
        if not topics:
            return []
        
        logger.info(f"[ranker] Ranking {len(topics)} topics...")
        
        # Compute max score for normalization (across all topics)
        max_score = max((t.score for t in topics), default=1)
        max_score = max(max_score, 1)  # avoid division by zero
        
        # Score each topic
        scored_topics = []
        for topic in topics:
            trend_score = self._compute_trend_score(topic, max_score)
            
            # Attach score to topic object
            topic.trend_score = trend_score
            scored_topics.append(topic)
        
        # Sort by trend score (descending)
        scored_topics.sort(key=lambda t: t.trend_score, reverse=True)
        
        # Assign ranks (1-based)
        for rank, topic in enumerate(scored_topics, 1):
            topic.rank = rank
        
        # Take top N
        top_topics = scored_topics[:self.top_n]
        
        logger.info(
            f"[ranker] Done — top {len(top_topics)} topics selected "
            f"(from {len(topics)} candidates)"
        )
        
        return top_topics

    # ==================================================================
    # SCORING COMPONENTS
    # ==================================================================

    def _compute_trend_score(self, topic: Topic, max_score: int) -> float:
        """
        Compute weighted trend score for a topic (0.0 to 1.0).
        """
        popularity = self._popularity_score(topic, max_score)
        recency = self._recency_score(topic)
        relevance = self._relevance_score(topic)
        cross_source = self._cross_source_score(topic)
        
        weighted_score = (
            self.weights["popularity"]   * popularity
            + self.weights["recency"]      * recency
            + self.weights["relevance"]    * relevance
            + self.weights["cross_source"] * cross_source
        )
        
        # Ensure 0-1 range
        return min(max(weighted_score, 0.0), 1.0)

    def _popularity_score(self, topic: Topic, max_score: int) -> float:
        """
        Normalize raw score to 0-1 using log scale.
        
        Why log scale?
        - Scores vary WIDELY (10 to 10000+)
        - Linear normalization makes top items dominate too much
        - Log scale gives fairer distribution
        
        Formula:
          score = log(1 + raw_score) / log(1 + max_score)
        """
        if topic.score <= 0:
            return 0.0
        
        numerator = math.log1p(topic.score)      # log(1 + score)
        denominator = math.log1p(max_score)      # log(1 + max)
        
        if denominator <= 0:
            return 0.0
        
        return numerator / denominator

    def _recency_score(self, topic: Topic) -> float:
        """
        Score based on how recent the topic is.
        
        Time decay:
          0 hours old   →  1.0 (fresh)
          6 hours old   →  0.9
          24 hours old  →  0.7
          48 hours old  →  0.5
          7 days old    →  0.2
          30 days old   →  0.05
          old/unknown   →  0.3 (safe default)
        
        Uses exponential decay: score = e^(-hours / 48)
        """
        if not topic.timestamp:
            return 0.3  # safe default
        
        try:
            # Parse the timestamp (handles both ISO with/without Z)
            ts = topic.timestamp
            if ts.endswith("Z"):
                ts = ts.replace("Z", "+00:00")
            
            topic_time = datetime.fromisoformat(ts)
            
            # Ensure timezone-aware
            if topic_time.tzinfo is None:
                topic_time = topic_time.replace(tzinfo=timezone.utc)
            
            now = datetime.now(timezone.utc)
            age_hours = (now - topic_time).total_seconds() / 3600
            
            # Future timestamps or invalid → default
            if age_hours < 0:
                return 0.5
            
            # Exponential decay: half-life of ~33 hours
            score = math.exp(-age_hours / 48)
            
            return min(max(score, 0.0), 1.0)
        
        except (ValueError, TypeError) as e:
            logger.debug(f"[ranker] Could not parse timestamp '{topic.timestamp}': {e}")
            return 0.3

    def _relevance_score(self, topic: Topic) -> float:
        """
        Score based on keyword match strength.
        
        Count how many relevance keywords appear in title + description.
        Normalize with diminishing returns (5+ matches = perfect).
        
        Title matches count 2x more than description matches.
        """
        title_lower = topic.title.lower() if topic.title else ""
        desc_lower = topic.description.lower() if topic.description else ""
        
        title_matches = sum(1 for kw in self.keywords if kw in title_lower)
        desc_matches = sum(1 for kw in self.keywords if kw in desc_lower)
        
        # Title matches weighted more
        weighted_matches = (title_matches * 2) + desc_matches
        
        # Normalize: 6+ weighted matches = perfect score
        score = min(weighted_matches / 6.0, 1.0)
        
        return score

    def _cross_source_score(self, topic: Topic) -> float:
        """
        Bonus for topics that appeared in multiple sources.
        
        Reasoning: If HN + Reddit + Twitter all discuss the same story,
        it's a genuine trend (not just one community's obsession).
        
        The deduplicator adds a tag like "sources:3" to merged topics.
        We parse that to get the source count.
        
        Score:
          1 source  → 0.0  (baseline, no bonus)
          2 sources → 0.4
          3 sources → 0.7
          4+ sources → 1.0
        """
        source_count = 1  # default
        
        # Look for the "sources:N" tag added by deduplicator
        for tag in topic.tags:
            if isinstance(tag, str) and tag.startswith("sources:"):
                try:
                    source_count = int(tag.split(":")[1])
                    break
                except (ValueError, IndexError):
                    continue
        
        # Also check if source string contains " | " (from merged topics)
        if source_count == 1 and " | " in topic.source:
            source_count = topic.source.count(" | ") + 1
        
        # Scoring curve
        if source_count >= 4:
            return 1.0
        elif source_count == 3:
            return 0.7
        elif source_count == 2:
            return 0.4
        else:
            return 0.0

    # ==================================================================
    # DEBUG / INSPECTION
    # ==================================================================

    def explain_ranking(self, topic: Topic, max_score: int) -> dict:
        """
        Return a breakdown of how a topic was scored.
        Useful for debugging why a topic is ranked high or low.
        """
        popularity = self._popularity_score(topic, max_score)
        recency = self._recency_score(topic)
        relevance = self._relevance_score(topic)
        cross_source = self._cross_source_score(topic)
        
        final = (
            self.weights["popularity"]   * popularity
            + self.weights["recency"]      * recency
            + self.weights["relevance"]    * relevance
            + self.weights["cross_source"] * cross_source
        )
        
        return {
            "title": topic.title[:60],
            "final_score": round(final, 3),
            "components": {
                "popularity":   {"raw": popularity, "weight": self.weights["popularity"],   "weighted": round(popularity * self.weights["popularity"], 3)},
                "recency":      {"raw": recency,    "weight": self.weights["recency"],      "weighted": round(recency * self.weights["recency"], 3)},
                "relevance":    {"raw": relevance,  "weight": self.weights["relevance"],    "weighted": round(relevance * self.weights["relevance"], 3)},
                "cross_source": {"raw": cross_source,"weight": self.weights["cross_source"],"weighted": round(cross_source * self.weights["cross_source"], 3)},
            }
        }


# ============================================================
# TEST — Run with real data from multiple scrapers
# ============================================================
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format=config.LOG_FORMAT,
        datefmt=config.LOG_DATE_FORMAT,
    )

    print("\n" + "=" * 70)
    print("   TREND RANKER — FULL PIPELINE TEST")
    print("=" * 70)
    
    print("\n📡 Step 1: Scraping topics from multiple sources...")
    print("-" * 70)
    
    # Import all scrapers
    from scrapers.hackernews_scraper import HackerNewsScraper
    from scrapers.devto_scraper import DevToScraper
    from scrapers.github_scraper import GitHubScraper
    from scrapers.google_news_scraper import GoogleNewsScraper
    from scrapers.medium_scraper import MediumScraper
    # Note: Skipping Reddit here to avoid 60-sec pacing delays in test
    # It will be included in main pipeline
    
    scrapers = [
        HackerNewsScraper(),
        DevToScraper(),
        GitHubScraper(),
        GoogleNewsScraper(),
        MediumScraper(),
    ]
    
    all_topics = []
    for scraper in scrapers:
        topics = scraper.safe_scrape()
        all_topics.extend(topics)
        print(f"   {scraper.source_name:15} : {len(topics):3} topics")
    
    print(f"\n   TOTAL RAW TOPICS: {len(all_topics)}")
    
    print("\n\n🔍 Step 2: Deduplicating topics...")
    print("-" * 70)
    
    from ranker.deduplicator import TopicDeduplicator
    dedup = TopicDeduplicator()
    unique_topics = dedup.deduplicate(all_topics)
    print(f"   UNIQUE TOPICS: {len(unique_topics)}")
    
    print("\n\n📊 Step 3: Ranking topics...")
    print("-" * 70)
    
    ranker = TrendRanker()
    top_topics = ranker.rank(unique_topics)
    
    print(f"\n\n" + "=" * 70)
    print(f"   🏆 TOP {len(top_topics)} TRENDING TOPICS")
    print("=" * 70)
    
    max_score = max((t.score for t in unique_topics), default=1)
    
    for topic in top_topics:
        print(f"\n#{topic.rank}  [Score: {topic.trend_score:.3f}]")
        print(f"     📌 {topic.title[:75]}")
        print(f"     🔗 {topic.url[:75]}")
        print(f"     📊 Source: {topic.source[:70]}")
        
        if topic.description:
            print(f"     💬 {topic.description[:120]}...")
        
        # Show score breakdown
        breakdown = ranker.explain_ranking(topic, max_score)
        components = breakdown["components"]
        print(f"     📈 Breakdown:")
        print(f"        Popularity  : {components['popularity']['raw']:.2f} × {components['popularity']['weight']} = {components['popularity']['weighted']}")
        print(f"        Recency     : {components['recency']['raw']:.2f} × {components['recency']['weight']} = {components['recency']['weighted']}")
        print(f"        Relevance   : {components['relevance']['raw']:.2f} × {components['relevance']['weight']} = {components['relevance']['weighted']}")
        print(f"        CrossSource : {components['cross_source']['raw']:.2f} × {components['cross_source']['weight']} = {components['cross_source']['weighted']}")
    
    print("\n" + "=" * 70)
    print(f"   ✅ Pipeline complete: {len(all_topics)} → {len(unique_topics)} → {len(top_topics)}")
    print("=" * 70 + "\n")