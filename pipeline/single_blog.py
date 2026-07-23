# pipeline/single_blog.py
# THE MAIN PIPELINE — turns a single Topic into a complete Blog
#
# Flow:
#   Topic
#     ↓
#   1. Research   (LLM call #1)
#     ↓
#   2. Outline    (LLM call #2)
#     ↓
#   3. Blog       (LLM call #3)
#     ↓
#   4. SEO        (LLM call #4)
#     ↓
#   5. Translate  (LLM call #5)
#     ↓
#   6. Image      (Unsplash API call)
#     ↓
#   7. Assemble bilingual blog JSON
#     ↓
#   8. Save to database
#     ↓
#   ✅ Complete Blog

import json
import logging
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
from scrapers.base_scraper import Topic
from research.researcher import TopicResearcher
from writer.outline_generator import OutlineGenerator
from writer.blog_writer import BlogWriter
from writer.translator import Translator
from seo.seo_packager import SEOPackager
from images.unsplash_fetcher import UnsplashFetcher, UnsplashError
from storage.blog_database import BlogDatabase, BlogStatus
from llm.openrouter_client import get_llm_client, LLMError

logger = logging.getLogger(__name__)


# ============================================================
# RESULT DATACLASS
# ============================================================
@dataclass
class PipelineResult:
    """Result of running the pipeline on one topic."""
    success: bool
    blog_id: Optional[str] = None
    blog_path: Optional[Path] = None
    error: Optional[str] = None
    steps_completed: list = field(default_factory=list)
    total_time_seconds: float = 0.0
    llm_calls: int = 0
    unsplash_calls: int = 0

    def summary(self) -> str:
        """Human-readable summary."""
        if self.success:
            return (
                f"✅ Blog {self.blog_id} generated successfully "
                f"in {self.total_time_seconds:.1f}s"
            )
        else:
            return (
                f"❌ Failed after {self.total_time_seconds:.1f}s at step "
                f"'{self.steps_completed[-1] if self.steps_completed else 'start'}'\n"
                f"   Error: {self.error}"
            )


# ============================================================
# PIPELINE
# ============================================================
class SingleBlogPipeline:
    """
    Orchestrates end-to-end blog generation for a single topic.
    
    Usage:
        pipeline = SingleBlogPipeline()
        result = pipeline.generate(topic)
        if result.success:
            print(f"Blog saved to: {result.blog_path}")
    """

    def __init__(self, database: Optional[BlogDatabase] = None):
        # Lazy-load components — creates them only when needed
        self._researcher = None
        self._outline_generator = None
        self._blog_writer = None
        self._seo_packager = None
        self._translator = None
        self._unsplash = None
        self._llm = None

        # Database for saving results
        self.db = database or BlogDatabase()

    # ==================================================================
    # LAZY-LOADED COMPONENTS
    # ==================================================================
    @property
    def researcher(self):
        if self._researcher is None:
            self._researcher = TopicResearcher()
        return self._researcher

    @property
    def outline_generator(self):
        if self._outline_generator is None:
            self._outline_generator = OutlineGenerator()
        return self._outline_generator

    @property
    def blog_writer(self):
        if self._blog_writer is None:
            self._blog_writer = BlogWriter()
        return self._blog_writer

    @property
    def seo_packager(self):
        if self._seo_packager is None:
            self._seo_packager = SEOPackager()
        return self._seo_packager

    @property
    def translator(self):
        if self._translator is None:
            self._translator = Translator()
        return self._translator

    @property
    def unsplash(self):
        if self._unsplash is None:
            self._unsplash = UnsplashFetcher()
        return self._unsplash

    @property
    def llm(self):
        if self._llm is None:
            self._llm = get_llm_client()
        return self._llm

    # ==================================================================
    # MAIN ENTRY POINT
    # ==================================================================
    def generate(self, topic: Topic) -> PipelineResult:
        """
        Generate a complete blog from a Topic.
        
        Args:
            topic: The Topic object to convert into a blog
        
        Returns:
            PipelineResult with success status + details
        """
        start_time = time.time()
        result = PipelineResult(success=False)

        # Get next blog ID
        blog_id = self.db.get_next_blog_id()
        result.blog_id = blog_id

        # Track initial LLM stats for delta calculation
        initial_llm_calls = self.llm.total_calls

        logger.info("")
        logger.info("=" * 70)
        logger.info(f"[pipeline] STARTING BLOG #{blog_id}")
        logger.info(f"[pipeline] Topic: {topic.title[:80]}")
        logger.info("=" * 70)

        try:
            # Step 1: Research
            logger.info(f"\n[pipeline] [1/7] Researching topic...")
            research = self._step_research(topic)
            result.steps_completed.append("research")

            # Step 2: Outline
            logger.info(f"\n[pipeline] [2/7] Generating outline...")
            outline = self._step_outline(research)
            result.steps_completed.append("outline")

            # Step 3: Blog content
            logger.info(f"\n[pipeline] [3/7] Writing blog content...")
            blog_data = self._step_write_blog(outline, research)
            result.steps_completed.append("blog")

            # Step 4: SEO metadata
            logger.info(f"\n[pipeline] [4/7] Generating SEO metadata...")
            seo = self._step_seo(outline, research, blog_data)
            result.steps_completed.append("seo")

            # Step 5: Translation
            logger.info(f"\n[pipeline] [5/7] Translating to Arabic...")
            bilingual = self._step_translate(outline, blog_data, seo)
            result.steps_completed.append("translate")

            # Step 6: Fetch image
            logger.info(f"\n[pipeline] [6/7] Fetching image from Unsplash...")
            image = self._step_fetch_image(seo)
            result.steps_completed.append("image")
            result.unsplash_calls = 1 if image else 0

            # Step 7: Assemble + save
            logger.info(f"\n[pipeline] [7/7] Assembling and saving blog...")
            blog_json = self._step_assemble(
                blog_id=blog_id,
                topic=topic,
                research=research,
                outline=outline,
                blog_data=blog_data,
                seo=seo,
                bilingual=bilingual,
                image=image,
                start_time=start_time,
                llm_calls=(self.llm.total_calls - initial_llm_calls),
            )
            blog_path = self.db.save_blog(blog_json)
            result.blog_path = blog_path
            result.steps_completed.append("save")

            # Success!
            result.success = True
            result.total_time_seconds = time.time() - start_time
            result.llm_calls = self.llm.total_calls - initial_llm_calls

            logger.info("=" * 70)
            logger.info(f"[pipeline] ✅ BLOG #{blog_id} COMPLETE")
            logger.info(f"[pipeline] Time: {result.total_time_seconds:.1f}s | "
                        f"LLM calls: {result.llm_calls} | "
                        f"Path: {blog_path.name}")
            logger.info("=" * 70)

            return result

        except Exception as e:
            # Failure — log and return
            result.success = False
            result.error = str(e)
            result.total_time_seconds = time.time() - start_time
            result.llm_calls = self.llm.total_calls - initial_llm_calls

            logger.error("=" * 70)
            logger.error(f"[pipeline] ❌ BLOG #{blog_id} FAILED")
            logger.error(f"[pipeline] Failed at step: {result.steps_completed[-1] if result.steps_completed else 'start'}")
            logger.error(f"[pipeline] Error: {e}")
            logger.error(f"[pipeline] Traceback: {traceback.format_exc()}")
            logger.error("=" * 70)

            return result

    # ==================================================================
    # INDIVIDUAL STEPS
    # ==================================================================
    def _step_research(self, topic: Topic) -> dict:
        return self.researcher.research(topic)

    def _step_outline(self, research: dict) -> dict:
        return self.outline_generator.generate(research)

    def _step_write_blog(self, outline: dict, research: dict) -> dict:
        return self.blog_writer.write(outline, research)

    def _step_seo(self, outline: dict, research: dict, blog_data: dict) -> dict:
        return self.seo_packager.package(outline, research, blog_data)

    def _step_translate(self, outline: dict, blog_data: dict, seo: dict) -> dict:
        arabic = self.translator.translate_blog(
            title=outline["title"],
            excerpt=blog_data["excerpt"],
            sections=blog_data["sections"],
            seo=seo,
            tags=seo["tags"],
            category=seo["category"],
        )

        english_data = {
            "title": outline["title"],
            "excerpt": blog_data["excerpt"],
            "sections": blog_data["sections"],
            "seo": seo,
            "tags": seo["tags"],
            "category": seo["category"],
        }

        return self.translator.merge_bilingual(english_data, arabic)

    def _step_fetch_image(self, seo: dict) -> Optional[dict]:
        """
        Fetch image from Unsplash. Non-fatal — returns None on failure.
        """
        try:
            keyword = seo.get("image_search_keyword", "technology")
            image = self.unsplash.fetch_image(
                keyword=keyword,
                fallback_keyword="technology",
                orientation="landscape",
            )
            return image
        except UnsplashError as e:
            logger.warning(f"[pipeline] Unsplash failed (non-fatal): {e}")
            return None
        except Exception as e:
            logger.warning(f"[pipeline] Unexpected image error (non-fatal): {e}")
            return None

    def _step_assemble(
        self,
        blog_id: str,
        topic: Topic,
        research: dict,
        outline: dict,
        blog_data: dict,
        seo: dict,
        bilingual: dict,
        image: Optional[dict],
        start_time: float,
        llm_calls: int,
    ) -> dict:
        """
        Build the final blog JSON matching our schema.
        """
        now_iso = datetime.now(timezone.utc).isoformat()

        # Build thumbnail data
        if image:
            thumbnail = {
                "url": image["url"],
                "thumbnail_url": image["thumbnail_url"],
                "full_url": image["full_url"],
                "search_keyword": image["search_keyword"],
                "alt_text": {
                    "en": image["alt_text"]["en"],
                    "ar": "",   # Not translated yet — could add later
                },
                "credit": image["credit"],
                "dimensions": image["dimensions"],
                "color": image.get("color", "#000000"),
            }
        else:
            thumbnail = {
                "url": None,
                "thumbnail_url": None,
                "full_url": None,
                "search_keyword": seo.get("image_search_keyword", ""),
                "alt_text": {"en": "", "ar": ""},
                "credit": None,
                "dimensions": None,
                "color": None,
                "error": "Image fetch failed",
            }

        # Convert bilingual sections into final format
        sections_final = self._finalize_sections(bilingual["sections"])

        # Word counts
        word_count_en = self._count_words(bilingual["sections"], lang="en")
        word_count_ar = self._count_words(bilingual["sections"], lang="ar")

        # Reading time (average adult reads 200-250 words/min)
        reading_time = max(1, round(word_count_en / 220))

        # Category slug
        category_en = bilingual["category"]["en"]
        category_slug = category_en.lower().replace(" ", "-")

        # Model used
        model_used = self.llm.models[self.llm.current_model_index] if self.llm else "unknown"

        # Build the final blog JSON
        blog = {
            "id": blog_id,
            "status": BlogStatus.DRAFT.value,
            "version": "1.0",

            "meta": {
                "created_at": now_iso,
                "updated_at": now_iso,
                "published_at": None,
                "views": 0,
            },

            "publisher": "Blog Planner Agent",
            "blog_link": None,

            "title": bilingual["title"],
            "excerpt": bilingual["excerpt"],
            "slug": seo["slug"],

            "category": {
                "en": bilingual["category"]["en"],
                "ar": bilingual["category"]["ar"],
                "slug": category_slug,
            },

            "tags": bilingual["tags"],

            "thumbnail": thumbnail,

            "sections": sections_final,

            "source_topic": {
                "original_title": topic.title,
                "original_url": topic.url,
                "sources": [topic.source] if isinstance(topic.source, str) else topic.source,
                "trend_score": getattr(topic, "trend_score", 0.0),
                "scraped_at": topic.timestamp,
            },

            "seo": {
                "seo_title": bilingual["seo"]["seo_title"],
                "meta_description": bilingual["seo"]["meta_description"],
                "focus_keyword": bilingual["seo"]["focus_keyword"],
                "secondary_keywords": bilingual["seo"]["secondary_keywords"],
            },

            "stats": {
                "word_count_en": word_count_en,
                "word_count_ar": word_count_ar,
                "reading_time_minutes": reading_time,
                "sections_count": len(sections_final),
            },

            "generation_stats": {
                "llm_calls": llm_calls,
                "unsplash_calls": 1 if image else 0,
                "generation_time_seconds": round(time.time() - start_time, 2),
                "model_used": model_used,
                "generation_date": now_iso,
            },
        }

        return blog

    def _finalize_sections(self, bilingual_sections: list) -> list:
        """
        Ensure sections are in the final expected format.
        (The translator's merge_bilingual already handles most of this.)
        """
        return bilingual_sections

    def _count_words(self, sections: list, lang: str = "en") -> int:
        """Count words in given language across all sections."""
        total = 0
        for section in sections:
            section_type = section.get("type", "")

            if section_type in ["heading", "paragraph", "quote"]:
                content = section.get("content", {})
                if isinstance(content, dict):
                    text = content.get(lang, "")
                else:
                    text = str(content)
                total += len(text.split())

            elif section_type == "list":
                items = section.get("items", [])
                for item in items:
                    if isinstance(item, dict):
                        text = item.get(lang, "")
                    else:
                        text = str(item)
                    total += len(text.split())

            elif section_type == "code":
                # Count only caption words, not code
                caption = section.get("caption", {})
                if isinstance(caption, dict):
                    text = caption.get(lang, "")
                else:
                    text = str(caption)
                total += len(text.split())

        return total


# ============================================================
# TEST — Generate blogs from real scraped topics
# ============================================================
if __name__ == "__main__":
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format=config.LOG_FORMAT,
        datefmt=config.LOG_DATE_FORMAT,
    )

    parser = argparse.ArgumentParser(description="Generate blogs from trending topics")
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of blogs to generate (default: 1)",
    )
    parser.add_argument(
        "--wait",
        type=int,
        default=60,
        help="Seconds to wait between blogs (default: 60)",
    )
    args = parser.parse_args()

    print("\n" + "=" * 70)
    print(f"   SINGLE BLOG PIPELINE — GENERATING {args.count} REAL BLOG(S)")
    print("=" * 70)

    # Import scrapers
    from scrapers.hackernews_scraper import HackerNewsScraper
    from scrapers.devto_scraper import DevToScraper
    from scrapers.github_scraper import GitHubScraper
    from ranker.deduplicator import TopicDeduplicator
    from ranker.trend_ranker import TrendRanker

    # Step 1: Scrape topics
    print(f"\n📡 Step 1: Scraping trending topics...")
    print(f"   (Using fast scrapers: HackerNews + Dev.to + GitHub)")
    print("-" * 70)

    all_topics = []
    for scraper in [HackerNewsScraper(), DevToScraper(), GitHubScraper()]:
        topics = scraper.safe_scrape()
        all_topics.extend(topics)
        print(f"   {scraper.source_name:15} : {len(topics):3} topics")

    print(f"\n   TOTAL: {len(all_topics)} raw topics")

    if not all_topics:
        print("\n❌ No topics found — check scrapers")
        sys.exit(1)

    # Step 2: Dedupe + rank
    print(f"\n🔍 Step 2: Deduplicating and ranking...")
    print("-" * 70)

    dedup = TopicDeduplicator()
    unique = dedup.deduplicate(all_topics)
    print(f"   Unique topics: {len(unique)}")

    ranker = TrendRanker()
    top_topics = ranker.rank(unique)
    print(f"   Top {len(top_topics)} selected")

    # Take only the number we need
    selected_topics = top_topics[:args.count]

    print(f"\n📋 Selected topics to blog about:")
    for i, t in enumerate(selected_topics, 1):
        print(f"   {i}. [{t.trend_score:.3f}] {t.title[:70]}")

    # Step 3: Generate blogs
    print(f"\n\n🚀 Step 3: Generating {len(selected_topics)} blog(s)...")
    print("-" * 70)

    pipeline = SingleBlogPipeline()
    results = []

    for i, topic in enumerate(selected_topics, 1):
        print(f"\n\n{'=' * 70}")
        print(f"   BLOG {i} OF {len(selected_topics)}")
        print(f"{'=' * 70}")

        result = pipeline.generate(topic)
        results.append(result)

        print(f"\n{result.summary()}")

        # Wait between blogs (unless it's the last one)
        if i < len(selected_topics):
            print(f"\n⏳ Waiting {args.wait}s before next blog (avoid rate limits)...")
            time.sleep(args.wait)

    # Final summary
    print("\n\n" + "=" * 70)
    print(f"   FINAL RESULTS — {len(results)} BLOG(S) ATTEMPTED")
    print("=" * 70)

    successes = [r for r in results if r.success]
    failures = [r for r in results if not r.success]

    print(f"\n   ✅ Successes: {len(successes)}")
    for r in successes:
        print(f"      • Blog #{r.blog_id} — {r.total_time_seconds:.1f}s — {r.blog_path.name if r.blog_path else 'N/A'}")

    print(f"\n   ❌ Failures: {len(failures)}")
    for r in failures:
        print(f"      • Blog #{r.blog_id} — Failed at '{r.steps_completed[-1] if r.steps_completed else 'start'}': {r.error[:100] if r.error else 'unknown'}")

    total_llm = sum(r.llm_calls for r in results)
    total_time = sum(r.total_time_seconds for r in results)

    print(f"\n   📊 Total LLM calls  : {total_llm}")
    print(f"   ⏱️  Total time       : {total_time:.1f}s ({total_time/60:.1f} min)")
    print(f"   💾 Blogs saved to   : {pipeline.db.blogs_dir}")

    # Show database state
    pipeline.db.print_summary()

    print("=" * 70 + "\n")