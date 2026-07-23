# seo/seo_packager.py
# Generates SEO metadata for the blog
# 
# Fields generated (all English — translator handles Arabic later):
#   - seo_title           (50-60 chars, optimized for Google SERP)
#   - meta_description    (150-160 chars, click-worthy)
#   - focus_keyword       (primary target keyword)
#   - secondary_keywords  (3-5 related keywords)
#   - slug                (URL-friendly)
#   - tags                (3-5 tags)
#   - category            (from fixed list)

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from llm.provider_factory import get_llm_client
from llm.base_client import LLMError

logger = logging.getLogger(__name__)


# ============================================================
# FIXED CATEGORIES (matches your website's category pages)
# ============================================================
CATEGORIES = [
    "Artificial Intelligence",
    "Machine Learning",
    "Programming",
    "Software Development",
    "Web Development",
    "Data Science",
    "Cybersecurity",
    "Cloud Computing",
    "DevOps",
    "Technology News",
]


class SEOPackager:
    """
    Generates SEO metadata + finalizes classification for a blog.
    
    Also picks the CATEGORY from the fixed list (not free-form).
    """

    SYSTEM_PROMPT = f"""You are an expert SEO strategist and content classifier.

Your job is to generate SEO metadata for blog posts that:
- Ranks well on Google
- Gets high click-through rates from search results
- Uses keywords naturally (no stuffing)
- Follows best practices for length limits

You MUST classify each blog into ONE of these exact categories:
{chr(10).join(f'  - "{cat}"' for cat in CATEGORIES)}

Do NOT invent new categories. Pick the SINGLE best fit from the list above.

OUTPUT FORMAT:
- Return ONLY valid JSON
- No markdown code fences
- No explanations outside JSON
- Follow the schema exactly"""

    def __init__(self):
        self.llm = get_llm_client()
        self.categories = CATEGORIES

    def package(self, outline: dict, research: dict, blog_data: dict) -> dict:
        """
        Generate all SEO metadata for a blog.
        
        Args:
            outline: OutlineGenerator output (has keywords, title)
            research: TopicResearcher output (has topic context)
            blog_data: BlogWriter output (has excerpt, sections)
        
        Returns:
            Dictionary with SEO fields (category, tags, keywords, meta, slug)
        """
        title = outline.get("title", "Blog Post")
        logger.info(f"[seo] Packaging SEO for: {title[:60]}...")

        user_prompt = self._build_prompt(outline, research, blog_data)

        try:
            seo = self.llm.complete_json(
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=1500,
                temperature=0.3,     # low temp — factual, focused
                task_name="SEO Packaging",
            )
        except LLMError as e:
            logger.error(f"[seo] LLM error: {e}")
            raise

        # Validate and clean
        seo = self._validate(seo, title)

        # Generate URL slug from title (deterministic, not LLM)
        seo["slug"] = self._generate_slug(seo.get("seo_title") or title)

        logger.info(
            f"[seo] ✓ Category: {seo['category']}, "
            f"Slug: {seo['slug'][:40]}..."
        )

        return seo

    def _build_prompt(self, outline: dict, research: dict, blog_data: dict) -> str:
        """Build the SEO generation prompt."""

        title = outline.get("title", "")
        excerpt = blog_data.get("excerpt", "")
        primary_kw = outline.get("primary_keyword", "")
        secondary_kws = outline.get("secondary_keywords", [])
        
        # Get overview snippet from research
        overview = research.get("overview", "")[:400]

        # Build the categories block for the prompt
        cats_str = "\n".join(f'  - "{cat}"' for cat in self.categories)

        prompt = f"""Generate SEO metadata for this blog.

BLOG TITLE: {title}

EXCERPT: {excerpt}

TOPIC OVERVIEW:
{overview}

SUGGESTED KEYWORDS FROM OUTLINE:
  Primary: {primary_kw}
  Secondary: {', '.join(secondary_kws) if secondary_kws else 'N/A'}

Generate SEO metadata with this EXACT JSON structure:

{{
  "seo_title": "The SEO-optimized title (50-60 chars, includes focus keyword, click-worthy)",
  "meta_description": "Compelling description for Google SERP (150-160 chars, includes keyword, has clear value promise)",
  "focus_keyword": "The main keyword this blog targets (2-4 words)",
  "secondary_keywords": [
    "related keyword 1",
    "related keyword 2",
    "related keyword 3",
    "related keyword 4"
  ],
  "tags": [
    "Tag 1",
    "Tag 2",
    "Tag 3",
    "Tag 4",
    "Tag 5"
  ],
  "category": "MUST be one of these EXACT strings",
  "alt_text_suggestion": "Suggested alt text for the featured image (5-10 words)",
  "image_search_keyword": "2-4 word search term for finding a featured image on Unsplash (e.g., 'artificial intelligence brain' or 'programming laptop')"
}}

FIXED CATEGORY LIST — Pick EXACTLY ONE:
{cats_str}

REQUIREMENTS:
1. seo_title must be 50-60 characters (very important for Google)
2. meta_description must be 150-160 characters (very important for Google)
3. Focus keyword should appear in seo_title naturally
4. Category MUST be one of the exact strings from the list above
5. Tags should be title-cased (e.g., "Machine Learning" not "machine learning")
6. image_search_keyword should be a SIMPLE 2-4 word phrase that would find good Unsplash results
   Good examples: "artificial intelligence", "programming laptop", "data analytics", "cloud servers"
   Bad examples: "AI agents transforming business" (too specific), "computer" (too generic)
7. Return ONLY the JSON object

Now generate the SEO metadata:"""

        return prompt

    def _validate(self, seo: dict, fallback_title: str) -> dict:
        """Validate and fill in defaults for missing fields."""
        defaults = {
            "seo_title": fallback_title[:60],
            "meta_description": "",
            "focus_keyword": "",
            "secondary_keywords": [],
            "tags": [],
            "category": "Technology News",
            "alt_text_suggestion": "",
            "image_search_keyword": "technology",
        }

        for key, default in defaults.items():
            if key not in seo or seo[key] is None:
                seo[key] = default
                logger.warning(f"[seo] Missing '{key}' — using default")

        # Ensure category is valid (fallback if not in list)
        if seo["category"] not in self.categories:
            logger.warning(
                f"[seo] Invalid category '{seo['category']}' — "
                f"falling back to 'Technology News'"
            )
            seo["category"] = "Technology News"

        # Ensure lists are lists
        if not isinstance(seo["secondary_keywords"], list):
            seo["secondary_keywords"] = []
        if not isinstance(seo["tags"], list):
            seo["tags"] = []

        # Trim to reasonable lengths
        seo["seo_title"] = seo["seo_title"][:70]
        seo["meta_description"] = seo["meta_description"][:170]
        seo["secondary_keywords"] = seo["secondary_keywords"][:5]
        seo["tags"] = seo["tags"][:6]

        # Clean tags (strip whitespace, title case)
        seo["tags"] = [str(t).strip() for t in seo["tags"] if str(t).strip()]

        return seo

    def _generate_slug(self, title: str) -> str:
        """
        Generate URL-safe slug from title.
        Uses python-slugify library.
        """
        try:
            from slugify import slugify
            slug = slugify(title, max_length=80, word_boundary=True)
        except ImportError:
            # Fallback: manual slug generation
            slug = title.lower()
            slug = re.sub(r"[^a-z0-9\s-]", "", slug)
            slug = re.sub(r"\s+", "-", slug).strip("-")
            slug = slug[:80]

        return slug or "untitled-blog"


# ============================================================
# TEST
# ============================================================
if __name__ == "__main__":
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format=config.LOG_FORMAT,
        datefmt=config.LOG_DATE_FORMAT,
    )

    print("\n" + "=" * 70)
    print("   SEO PACKAGER — TEST RUN")
    print("=" * 70)

    # Load previous test outputs
    outline_file = Path("test_outline_output.json")
    research_file = Path("test_research_output.json")
    blog_file = Path("test_blog_output.json")

    if not all(f.exists() for f in [outline_file, research_file, blog_file]):
        print(f"\n❌ Missing test files. Run these first:")
        print(f"   python research/researcher.py")
        print(f"   python writer/outline_generator.py")
        print(f"   python writer/blog_writer.py")
        sys.exit(1)

    with open(outline_file, "r", encoding="utf-8") as f:
        outline = json.load(f)
    with open(research_file, "r", encoding="utf-8") as f:
        research = json.load(f)
    with open(blog_file, "r", encoding="utf-8") as f:
        blog_data = json.load(f)

    print(f"\n📌 Blog title: {outline.get('title', 'N/A')}")
    print(f"\n🎯 Generating SEO metadata (takes 15-30 seconds)...\n")

    packager = SEOPackager()

    try:
        seo = packager.package(outline, research, blog_data)

        print("\n" + "=" * 70)
        print("   SEO METADATA GENERATED")
        print("=" * 70)

        print(f"\n📌 SEO TITLE ({len(seo['seo_title'])} chars):")
        print(f"   {seo['seo_title']}")

        print(f"\n📝 META DESCRIPTION ({len(seo['meta_description'])} chars):")
        print(f"   {seo['meta_description']}")

        print(f"\n🔑 FOCUS KEYWORD:")
        print(f"   {seo['focus_keyword']}")

        print(f"\n🔎 SECONDARY KEYWORDS ({len(seo['secondary_keywords'])}):")
        for kw in seo['secondary_keywords']:
            print(f"   - {kw}")

        print(f"\n🏷️  TAGS ({len(seo['tags'])}):")
        for tag in seo['tags']:
            print(f"   - {tag}")

        print(f"\n📂 CATEGORY: {seo['category']}")

        print(f"\n🔗 URL SLUG: {seo['slug']}")

        print(f"\n🖼️  IMAGE SEARCH KEYWORD (for Unsplash):")
        print(f"   \"{seo['image_search_keyword']}\"")

        print(f"\n♿ ALT TEXT SUGGESTION:")
        print(f"   {seo['alt_text_suggestion']}")

        # Save output
        output_file = Path("test_seo_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(seo, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Full SEO data saved to: {output_file}")

        print("\n" + "=" * 70)
        print("   ✅ SEO packaging complete!")
        print("=" * 70 + "\n")

    except LLMError as e:
        print(f"\n❌ LLM Error: {e}")
        sys.exit(1)