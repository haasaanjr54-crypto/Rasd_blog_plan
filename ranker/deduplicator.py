# ranker/deduplicator.py
# Detect and merge duplicate topics from different sources
# 
# Why we need this:
# - Same news story appears on HN, Reddit, Google News, Medium simultaneously
# - We want to KEEP the topic but MERGE scores (higher confidence)
# - Fuzzy matching handles slight title variations
# 
# Uses Python's built-in difflib (no external NLP deps needed)

import logging
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import Topic

logger = logging.getLogger(__name__)


class TopicDeduplicator:
    """
    Deduplicate topics using fuzzy title matching.
    
    Strategy:
    1. Normalize titles (lowercase, remove punctuation, common words)
    2. Compare each pair using sequence similarity ratio
    3. If similarity > threshold, merge into one topic
    4. Merged topic keeps highest score + tracks all sources
    """

    def __init__(self, threshold: float = None):
        """
        Args:
            threshold: Similarity 0.0-1.0. Higher = stricter.
                      Default from config (0.75).
        """
        self.threshold = threshold or config.DEDUP_SIMILARITY_THRESHOLD
        
        # Words to ignore during comparison (common noise)
        self.stopwords = {
            "a", "an", "the", "is", "are", "was", "were", "be", "been",
            "for", "of", "in", "on", "at", "to", "from", "with", "by",
            "and", "or", "but", "if", "then", "so", "as", "how", "why",
            "what", "when", "where", "who", "which", "this", "that",
            "these", "those", "new", "just", "now", "today", "tomorrow",
            "we", "you", "they", "it", "its", "your", "my", "our",
            "will", "would", "could", "should", "can", "may", "might",
            "has", "have", "had", "do", "does", "did", "get", "gets",
            "released", "launches", "announces", "unveils", "reveals",
            "vs", "via", "using", "with", "without",
        }

    def deduplicate(self, topics: list[Topic]) -> list[Topic]:
        """
        Main entry point — remove duplicates from a list of topics.
        
        Args:
            topics: List of Topic objects from various scrapers
        
        Returns:
            Deduplicated list (may be shorter than input)
        """
        if not topics:
            return []
        
        logger.info(f"[dedup] Starting with {len(topics)} topics")
        
        # Pre-compute normalized titles for efficiency
        normalized = [(topic, self._normalize_title(topic.title)) for topic in topics]
        
        # Track which topics have been merged
        merged_indices = set()
        result = []
        
        for i, (topic_a, norm_a) in enumerate(normalized):
            if i in merged_indices:
                continue
            
            # This topic is unique so far — collect duplicates to merge
            duplicates_of_a = [topic_a]
            
            for j, (topic_b, norm_b) in enumerate(normalized[i + 1:], start=i + 1):
                if j in merged_indices:
                    continue
                
                if self._are_similar(norm_a, norm_b):
                    duplicates_of_a.append(topic_b)
                    merged_indices.add(j)
                    logger.debug(
                        f"[dedup] Merged: '{topic_b.title[:50]}' → '{topic_a.title[:50]}'"
                    )
            
            # Merge all duplicates into one topic
            merged_topic = self._merge_topics(duplicates_of_a)
            result.append(merged_topic)
        
        removed = len(topics) - len(result)
        logger.info(
            f"[dedup] Done — {len(result)} unique topics "
            f"(removed {removed} duplicates)"
        )
        
        return result

    def _normalize_title(self, title: str) -> str:
        """
        Normalize title for comparison.
        
        Steps:
        1. Lowercase
        2. Remove punctuation and special chars
        3. Remove stopwords
        4. Collapse whitespace
        
        Example:
          "OpenAI Announces GPT-5: A New Model!" → "openai gpt5 model"
        """
        if not title:
            return ""
        
        # Lowercase
        text = title.lower()
        
        # Remove common URL/formatting patterns
        text = re.sub(r"\[.*?\]", " ", text)      # [Discussion], [Paper], etc
        text = re.sub(r"\(.*?\)", " ", text)      # (2024), (Update), etc
        text = re.sub(r"https?://\S+", " ", text) # URLs
        
        # Remove punctuation and special chars (keep letters/numbers/spaces)
        text = re.sub(r"[^a-z0-9\s]", " ", text)
        
        # Split into words, remove stopwords and very short words
        words = [
            w for w in text.split()
            if w not in self.stopwords and len(w) > 2
        ]
        
        return " ".join(words)

    def _are_similar(self, norm_a: str, norm_b: str) -> bool:
        """
        Check if two normalized titles are similar enough to be duplicates.
        
        Uses multiple checks:
        1. Sequence similarity ratio (difflib)
        2. Word overlap ratio (Jaccard-like)
        
        Returns True if EITHER check passes.
        """
        if not norm_a or not norm_b:
            return False
        
        # Check 1: Sequence similarity (character-level)
        seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
        if seq_ratio >= self.threshold:
            return True
        
        # Check 2: Word overlap (word-level)
        words_a = set(norm_a.split())
        words_b = set(norm_b.split())
        
        if not words_a or not words_b:
            return False
        
        # Jaccard similarity: intersection / union
        intersection = words_a & words_b
        union = words_a | words_b
        jaccard = len(intersection) / len(union) if union else 0.0
        
        # Also check: what % of the smaller title is in the larger one?
        smaller = min(len(words_a), len(words_b))
        overlap_ratio = len(intersection) / smaller if smaller > 0 else 0.0
        
        # If most words overlap AND both have multiple words, likely duplicate
        if jaccard >= 0.6 and smaller >= 3:
            return True
        if overlap_ratio >= 0.8 and smaller >= 4:
            return True
        
        return False

    def _merge_topics(self, topics: list[Topic]) -> Topic:
        """
        Merge multiple duplicate topics into one.
        
        Strategy:
        - Keep topic with highest score as the base
        - Combine scores (weighted average, boosted by count)
        - Merge tags and sources
        - Track how many sources found this topic (for ranking bonus)
        """
        if len(topics) == 1:
            # No merging needed — just add source count for consistency
            topic = topics[0]
            topic.tags = list(topic.tags) + [f"sources:1"]
            return topic
        
        # Pick the topic with highest score as base
        base = max(topics, key=lambda t: t.score)
        
        # Combine scores: weighted by number of sources
        # If 3 sources found it, score gets a boost
        total_score = sum(t.score for t in topics)
        avg_score = total_score / len(topics)
        merged_score = int(avg_score * (1 + 0.2 * len(topics)))
        
        # Merge sources
        all_sources = list({t.source for t in topics})
        source_str = " | ".join(all_sources[:3])
        if len(all_sources) > 3:
            source_str += f" +{len(all_sources) - 3} more"
        
        # Merge tags (deduplicated)
        all_tags = []
        seen_tags = set()
        for topic in topics:
            for tag in topic.tags:
                if tag not in seen_tags:
                    all_tags.append(tag)
                    seen_tags.add(tag)
        
        # Add metadata tag for source count (used by ranker)
        all_tags.append(f"sources:{len(topics)}")
        
        # Longest description wins
        best_desc = max((t.description for t in topics), key=len, default="")
        
        # Create merged topic
        merged = Topic(
            title=base.title,          # Use base title (highest scoring)
            url=base.url,              # Use base URL
            source=source_str,         # Combined source list
            score=merged_score,        # Boosted score
            timestamp=base.timestamp,  # Base timestamp
            description=best_desc,     # Longest description
            tags=all_tags,             # All unique tags
            author=base.author,
        )
        
        return merged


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
    print("   DEDUPLICATOR — TEST RUN")
    print("=" * 70)

    # Create test topics with some duplicates
    test_topics = [
        Topic(
            title="OpenAI Announces GPT-5 with Breakthrough Reasoning",
            url="https://openai.com/gpt5",
            source="hackernews",
            score=500,
            description="A new model...",
        ),
        Topic(
            title="OpenAI unveils GPT-5, the new reasoning model",
            url="https://reddit.com/r/openai/comments/xyz",
            source="reddit/r/OpenAI",
            score=300,
            description="Reddit discussion about GPT-5...",
        ),
        Topic(
            title="Anthropic Releases Claude 4 with Better Coding",
            url="https://anthropic.com/claude4",
            source="devto",
            score=200,
            description="Claude 4 has arrived...",
        ),
        Topic(
            title="GPT-5 announcement: reasoning breakthrough for OpenAI",
            url="https://news.google.com/gpt5-article",
            source="google_news",
            score=100,
            description="News coverage of GPT-5...",
        ),
        Topic(
            title="How to Build a RAG System with LangChain",
            url="https://medium.com/rag-tutorial",
            source="medium",
            score=150,
            description="Tutorial on RAG systems...",
        ),
        Topic(
            title="Claude 4 launched by Anthropic — better at coding",
            url="https://hn.com/claude4",
            source="hackernews",
            score=250,
            description="HN discussion...",
        ),
    ]

    print(f"\nInput: {len(test_topics)} topics (with duplicates)")
    for i, t in enumerate(test_topics, 1):
        print(f"  {i}. [{t.source}] {t.title}")

    print(f"\n\nDeduplicating (threshold={config.DEDUP_SIMILARITY_THRESHOLD})...\n")
    
    dedup = TopicDeduplicator()
    unique = dedup.deduplicate(test_topics)

    print(f"\n" + "=" * 70)
    print(f"   RESULTS: {len(unique)} unique topics")
    print("=" * 70)
    for i, t in enumerate(unique, 1):
        print(f"\n{i}. Score: {t.score}")
        print(f"   📌 {t.title}")
        print(f"   🔗 {t.url}")
        print(f"   📊 Sources: {t.source}")
        print(f"   🏷️  Tags: {', '.join(t.tags[-3:])}")
    
    print("\n" + "=" * 70 + "\n")