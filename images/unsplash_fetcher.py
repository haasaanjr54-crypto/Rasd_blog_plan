# images/unsplash_fetcher.py
# Fetches high-quality featured images from Unsplash API
#
# Uses the official Unsplash API:
#   GET /search/photos?query=KEYWORD&per_page=5
#
# Features:
# - Returns image URL + metadata (photographer, credit)
# - Caches results locally (avoid re-fetching same keyword)
# - Handles rate limits (50 req/hour free tier)
# - Fallback keyword system if search returns nothing
# - Auto-selects best landscape image for blog headers
#
# Requires: UNSPLASH_ACCESS_KEY in .env

import hashlib
import json
import logging
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv  # type: ignore
load_dotenv(override=True)

import os
import config

logger = logging.getLogger(__name__)


# ============================================================
# EXCEPTIONS
# ============================================================
class UnsplashError(Exception):
    """Unsplash API error."""
    pass


# ============================================================
# FETCHER
# ============================================================
class UnsplashFetcher:
    """
    Fetches images from Unsplash based on search keywords.

    Free tier limits:
    - 50 requests per hour (demo apps)
    - Requires attribution (we auto-include this)

    Caching:
    - Results cached for 7 days per keyword
    - Same keyword = instant response after first fetch
    """

    BASE_URL = "https://api.unsplash.com"
    CACHE_DURATION_DAYS = 7
    RATE_LIMIT_DELAY = 2.0     # seconds between requests (safe)

    def __init__(self):
        # Load API key from .env
        self.access_key = os.getenv("UNSPLASH_ACCESS_KEY", "").strip()

        if not self.access_key:
            raise UnsplashError(
                "UNSPLASH_ACCESS_KEY not found in .env\n"
                "Get free key: https://unsplash.com/oauth/applications"
            )

        # Cache directory
        self.cache_dir = Path(__file__).parent.parent / ".cache" / "unsplash"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Stats tracking
        self.total_calls = 0
        self.cache_hits = 0
        self.api_calls = 0
        self.last_request_time = 0.0

    # ==================================================================
    # MAIN METHOD
    # ==================================================================
    def fetch_image(
        self,
        keyword: str,
        fallback_keyword: str = "technology",
        orientation: str = "landscape",
    ) -> dict:
        """
        Fetch a featured image for a blog.

        Args:
            keyword: Primary search term (e.g., "artificial intelligence")
            fallback_keyword: Used if primary returns nothing
            orientation: "landscape" | "portrait" | "squarish"

        Returns:
            Dictionary with image data (matches our blog JSON schema):
              {
                "url": "https://images.unsplash.com/photo-abc...",
                "thumbnail_url": "https://images.unsplash.com/photo-abc?w=400",
                "full_url": "https://images.unsplash.com/photo-abc",
                "search_keyword": "artificial intelligence",
                "alt_text": {
                  "en": "Description...",
                  "ar": ""    (will be filled by translator later)
                },
                "credit": {
                  "photographer": "John Doe",
                  "photographer_url": "https://unsplash.com/@johndoe",
                  "source": "Unsplash",
                  "source_url": "https://unsplash.com/photos/abc"
                },
                "dimensions": {"width": 1920, "height": 1080}
              }

        Raises:
            UnsplashError: If no image found even with fallback
        """
        self.total_calls += 1
        keyword = keyword.strip().lower()

        logger.info(f"[unsplash] Searching for: '{keyword}'")

        # Try primary keyword
        photo = self._search_and_pick(keyword, orientation)

        # Try fallback if no results
        if not photo and fallback_keyword:
            logger.warning(
                f"[unsplash] No results for '{keyword}' — "
                f"trying fallback '{fallback_keyword}'"
            )
            photo = self._search_and_pick(fallback_keyword, orientation)
            keyword = fallback_keyword

        if not photo:
            raise UnsplashError(
                f"No images found for '{keyword}' or fallback '{fallback_keyword}'"
            )

        # Build our standardized image dict
        image_data = self._build_image_dict(photo, keyword)
        logger.info(
            f"[unsplash] ✓ Found image by {image_data['credit']['photographer']}"
        )

        return image_data

    # ==================================================================
    # SEARCH + CACHE
    # ==================================================================
    def _search_and_pick(
        self, keyword: str, orientation: str
    ) -> Optional[dict]:
        """
        Search Unsplash and pick the best result.
        Uses cache if available (7-day TTL).
        """
        # Try cache first
        cached = self._load_from_cache(keyword, orientation)
        if cached:
            self.cache_hits += 1
            logger.info(f"[unsplash] 📦 Cache hit for '{keyword}'")
            return self._pick_best_photo(cached)

        # Cache miss — hit API
        results = self._search_api(keyword, orientation)

        if not results:
            return None

        # Save to cache
        self._save_to_cache(keyword, orientation, results)

        return self._pick_best_photo(results)

    def _search_api(
        self, keyword: str, orientation: str, per_page: int = 5
    ) -> list:
        """
        Perform the actual Unsplash API search.
        Returns list of photo objects.
        """
        # Enforce rate limiting
        self._wait_between_requests()

        url = f"{self.BASE_URL}/search/photos"
        params = {
            "query": keyword,
            "per_page": per_page,
            "orientation": orientation,
            "content_filter": "high",     # Family-safe
            "order_by": "relevant",
        }
        headers = {
            "Authorization": f"Client-ID {self.access_key}",
            "Accept-Version": "v1",
        }

        try:
            with httpx.Client(timeout=15) as client:
                response = client.get(url, params=params, headers=headers)

            self.last_request_time = time.time()
            self.api_calls += 1

            # Handle response
            if response.status_code == 401:
                raise UnsplashError(
                    "Unsplash API key invalid or unauthorized. "
                    "Check UNSPLASH_ACCESS_KEY in .env"
                )
            elif response.status_code == 403:
                raise UnsplashError(
                    "Unsplash returned 403. Account may not be verified yet."
                )
            elif response.status_code == 429:
                # Log rate limit info
                remaining = response.headers.get("X-Ratelimit-Remaining", "?")
                logger.warning(
                    f"[unsplash] Rate limited! Remaining: {remaining}/hour"
                )
                raise UnsplashError("Unsplash rate limit hit — wait 1 hour")
            elif response.status_code != 200:
                raise UnsplashError(
                    f"Unsplash API error {response.status_code}: {response.text[:200]}"
                )

            # Log remaining quota
            remaining = response.headers.get("X-Ratelimit-Remaining", "?")
            limit = response.headers.get("X-Ratelimit-Limit", "?")
            logger.info(f"[unsplash] Rate limit: {remaining}/{limit}")

            data = response.json()
            results = data.get("results", [])
            total = data.get("total", 0)

            logger.info(
                f"[unsplash] Found {total:,} results for '{keyword}', "
                f"got {len(results)}"
            )

            return results

        except httpx.RequestError as e:
            raise UnsplashError(f"Network error: {e}")

    def _pick_best_photo(self, results: list) -> Optional[dict]:
        """
        Pick the best photo from search results.

        Strategy:
        1. Prefer photos with high likes count
        2. Prefer photos with descriptions (usually better quality)
        3. Prefer landscape orientation
        """
        if not results:
            return None

        # Score each photo
        scored = []
        for photo in results:
            score = 0

            # Likes count (main signal)
            likes = photo.get("likes", 0) or 0
            score += likes * 0.5

            # Has description = higher quality
            if photo.get("description") or photo.get("alt_description"):
                score += 100

            # Prefer landscape aspect ratio
            width = photo.get("width", 0)
            height = photo.get("height", 0)
            if width > 0 and height > 0:
                ratio = width / height
                if 1.3 <= ratio <= 2.0:   # good landscape ratio
                    score += 50

            scored.append((score, photo))

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)

        return scored[0][1]     # return highest-scored photo

    # ==================================================================
    # ALT TEXT CLEANER
    # ==================================================================
    def _clean_alt_text(self, raw_alt: str, keyword: str) -> str:
        """
        Clean and validate alt text from Unsplash.
        
        Photographers sometimes put URLs, personal info, or watermarks 
        in descriptions. This filters those out.
        """
        import re
        
        if not raw_alt:
            return f"Image related to {keyword}"
        
        text = raw_alt.strip()
        
        # Remove URLs (http://, https://, www.)
        text = re.sub(r'https?://\S+', '', text)
        text = re.sub(r'www\.\S+', '', text)
        
        # Remove personal patterns like "My art:", "Follow me:", etc.
        patterns_to_remove = [
            r'my art\s*:?',
            r'my instagram\s*:?',
            r'follow me\s*:?',
            r'my portfolio\s*:?',
            r'my work\s*:?',
            r'my website\s*:?',
            r'more at\s*:?',
            r'check out\s*:?',
            r'ig\s*:?',
            r'instagram\s*:?\s*@?\w*',
            r'@\w+',        # Social handles
        ]
        for pattern in patterns_to_remove:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE)
        
        # Clean whitespace and punctuation
        text = re.sub(r'\s+', ' ', text).strip()
        text = text.strip(':;,.- ')
        
        # If nothing meaningful left, use keyword-based fallback
        if len(text) < 15:
            return f"Image showing {keyword}"
        
        # Capitalize and truncate
        text = text.capitalize()
        if len(text) > 120:
            text = text[:120].rsplit(" ", 1)[0] + "..."
        
        return text

    # ==================================================================
    # IMAGE DICT BUILDER
    # ==================================================================
    def _build_image_dict(self, photo: dict, keyword: str) -> dict:
        """
        Convert Unsplash photo object to our standardized image dict.
        """
        urls = photo.get("urls", {})
        user = photo.get("user", {})
        links = photo.get("links", {})

        # Build attribution URL with tracking (required by Unsplash)
        photographer_url = (
            f"{user.get('links', {}).get('html', 'https://unsplash.com')}"
            f"?utm_source=blog_planner_agent&utm_medium=referral"
        )

        source_url = (
            f"{links.get('html', 'https://unsplash.com')}"
            f"?utm_source=blog_planner_agent&utm_medium=referral"
        )

        # Get description for alt text
        # Prefer alt_description (usually cleaner), fall back to description
        raw_alt = (
            photo.get("alt_description")
            or photo.get("description")
            or ""
        )
        alt_en = self._clean_alt_text(raw_alt, keyword)

        return {
            "url": urls.get("regular", ""),          # 1080px wide (perfect for blog)
            "thumbnail_url": urls.get("small", ""),   # 400px wide (for previews)
            "full_url": urls.get("full", ""),         # original size
            "search_keyword": keyword,
            "alt_text": {
                "en": alt_en,
                "ar": "",    # translator will fill this later
            },
            "credit": {
                "photographer": user.get("name", "Unknown"),
                "photographer_url": photographer_url,
                "source": "Unsplash",
                "source_url": source_url,
                "unsplash_id": photo.get("id", ""),
            },
            "dimensions": {
                "width": photo.get("width", 0),
                "height": photo.get("height", 0),
            },
            "color": photo.get("color", "#000000"),   # Dominant color for placeholder
        }

    # ==================================================================
    # CACHING
    # ==================================================================
    def _get_cache_path(self, keyword: str, orientation: str) -> Path:
        """Generate cache file path for a keyword+orientation combo."""
        key = f"{keyword}_{orientation}"
        hash_id = hashlib.md5(key.encode()).hexdigest()[:12]
        # Include readable keyword in filename for debugging
        safe_keyword = "".join(c if c.isalnum() else "_" for c in keyword)[:40]
        return self.cache_dir / f"{safe_keyword}_{hash_id}.json"

    def _load_from_cache(self, keyword: str, orientation: str) -> Optional[list]:
        """Load cached results if fresh."""
        cache_path = self._get_cache_path(keyword, orientation)

        if not cache_path.exists():
            return None

        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)

            # Check freshness
            cached_time = datetime.fromisoformat(cached["cached_at"])
            age = datetime.now(timezone.utc) - cached_time

            if age > timedelta(days=self.CACHE_DURATION_DAYS):
                logger.debug(f"[unsplash] Cache expired for '{keyword}'")
                return None

            return cached.get("results", [])

        except Exception as e:
            logger.debug(f"[unsplash] Cache read failed: {e}")
            return None

    def _save_to_cache(self, keyword: str, orientation: str, results: list):
        """Save results to cache."""
        cache_path = self._get_cache_path(keyword, orientation)

        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({
                    "cached_at": datetime.now(timezone.utc).isoformat(),
                    "keyword": keyword,
                    "orientation": orientation,
                    "count": len(results),
                    "results": results,
                }, f, ensure_ascii=False, indent=2)

            logger.debug(f"[unsplash] 💾 Cached {len(results)} results for '{keyword}'")

        except Exception as e:
            logger.warning(f"[unsplash] Cache save failed: {e}")

    # ==================================================================
    # RATE LIMITING
    # ==================================================================
    def _wait_between_requests(self):
        """Enforce delay between API requests."""
        elapsed = time.time() - self.last_request_time
        needed = self.RATE_LIMIT_DELAY - elapsed
        if needed > 0:
            time.sleep(needed)

    # ==================================================================
    # STATS + UTILITIES
    # ==================================================================
    def get_stats(self) -> dict:
        """Return usage statistics."""
        return {
            "total_calls": self.total_calls,
            "cache_hits": self.cache_hits,
            "api_calls": self.api_calls,
            "cache_hit_rate": (
                f"{(self.cache_hits / self.total_calls * 100):.1f}%"
                if self.total_calls > 0 else "N/A"
            ),
        }

    def clear_cache(self):
        """Delete all cached Unsplash results."""
        count = 0
        for cache_file in self.cache_dir.glob("*.json"):
            cache_file.unlink()
            count += 1
        logger.info(f"[unsplash] 🗑️  Cleared {count} cache files")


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
    print("   UNSPLASH FETCHER — TEST RUN")
    print("=" * 70)

    try:
        fetcher = UnsplashFetcher()

        # Load the SEO output to get the real image keyword
        seo_file = Path("test_seo_output.json")

        if seo_file.exists():
            print(f"\n📂 Loading image keyword from: {seo_file}")
            with open(seo_file, "r", encoding="utf-8") as f:
                seo = json.load(f)
            keyword = seo.get("image_search_keyword", "artificial intelligence")
            print(f"   Keyword: '{keyword}'")
        else:
            keyword = "artificial intelligence business"
            print(f"\n⚠️  No test_seo_output.json — using default keyword: '{keyword}'")

        print(f"\n🔍 Fetching image for: '{keyword}'...\n")

        image = fetcher.fetch_image(
            keyword=keyword,
            fallback_keyword="technology",
        )

        print("\n" + "=" * 70)
        print("   IMAGE FOUND!")
        print("=" * 70)

        print(f"\n🖼️  IMAGE URLS:")
        print(f"   Thumbnail : {image['thumbnail_url']}")
        print(f"   Regular   : {image['url'][:80]}...")
        print(f"   Full      : {image['full_url'][:80]}...")

        print(f"\n📐 DIMENSIONS: {image['dimensions']['width']} x {image['dimensions']['height']}")
        print(f"🎨 DOMINANT COLOR: {image['color']}")

        print(f"\n👤 CREDIT:")
        print(f"   Photographer  : {image['credit']['photographer']}")
        print(f"   Profile       : {image['credit']['photographer_url']}")
        print(f"   Photo page    : {image['credit']['source_url']}")

        print(f"\n♿ ALT TEXT (EN):")
        print(f"   {image['alt_text']['en']}")

        print(f"\n🔎 SEARCH KEYWORD: {image['search_keyword']}")

        # Test 2: Second call should hit cache
        print("\n" + "=" * 70)
        print("   🧪 CACHE TEST — Same keyword should be INSTANT")
        print("=" * 70)

        start = time.time()
        image2 = fetcher.fetch_image(keyword=keyword)
        elapsed = time.time() - start

        print(f"\n⏱️  Second call took: {elapsed:.3f}s")
        print(f"   (should be very fast — cache hit)")

        # Print stats
        print("\n" + "=" * 70)
        print("   USAGE STATS")
        print("=" * 70)
        for key, value in fetcher.get_stats().items():
            print(f"   {key}: {value}")

        # Save output
        output_file = Path("test_image_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(image, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Image data saved to: {output_file}")

        print("\n" + "=" * 70)
        print("   ✅ Unsplash fetcher works!")
        print("=" * 70 + "\n")

    except UnsplashError as e:
        print(f"\n❌ Unsplash Error: {e}")
        sys.exit(1)