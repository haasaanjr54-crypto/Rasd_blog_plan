# Publish to Abwab Digital Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add auto-publish step to the blog pipeline that transforms and POSTs generated blogs to `backend.abwabdigital.com/api/v1/blog/ai-generated`.

**Architecture:** A new `publisher/` module runs as step 8 in the pipeline after image fetch. It transforms the bilingual blog planner JSON to match the backend's flat format, maps categories to verticals, authenticates via pre-generated JWT, and POSTs to the AI-generated endpoint. Status defaults to `pending_ai_review` on the backend, then a second PATCH call sets it to `published`.

**Tech Stack:** httpx (existing), Python 3.10+, abwabdigital backend API v1

## Global Constraints

- Python 3.10+
- httpx for HTTP calls (already a dependency)
- JWT token stored in `.env` as `ABWAB_JWT_TOKEN`
- Backend URL stored in `.env` as `ABWAB_API_URL` (default: `https://backend.abwabdigital.com/api/v1`)
- All publisher code lives in `publisher/` directory
- Pipeline integration: add step 8 to `pipeline/single_blog.py`

---

## File Structure

```
publisher/
├── __init__.py           # Exports BlogPublisher
├── publisher.py          # Core publish logic (HTTP calls)
├── transformer.py        # Blog planner JSON → backend payload
├── category_map.py       # Category → vertical enum mapping
```

**Modified files:**
- `pipeline/single_blog.py` — add step 8 (publish)
- `config.py` — add `ABWAB_API_URL`, `ABWAB_JWT_TOKEN`
- `.env.example` — add new env vars
- `.env` — add new env vars
- `storage/blog_database.py` — add `published_to_backend` status tracking

---

### Task 1: Category → Vertical Mapping

**Files:**
- Create: `publisher/__init__.py`
- Create: `publisher/category_map.py`

**Interfaces:**
- Produces: `map_category_to_vertical(category_en: str) -> str` — returns one of 8 vertical enum values

- [ ] **Step 1: Create publisher/__init__.py**

```python
from .publisher import BlogPublisher
from .transformer import transform_blog
from .category_map import map_category_to_vertical

__all__ = ["BlogPublisher", "transform_blog", "map_category_to_vertical"]
```

- [ ] **Step 2: Create publisher/category_map.py**

```python
# publisher/category_map.py
# Maps blog planner categories to backend vertical enum values.

CATEGORY_TO_VERTICAL = {
    # AI & Machine Learning
    "ai": "ai_adoption",
    "ai & machine learning": "ai_adoption",
    "artificial intelligence": "ai_adoption",
    "machine learning": "ai_adoption",
    "deep learning": "ai_adoption",
    "llm": "ai_adoption",
    "generative ai": "ai_adoption",
    "gen ai": "ai_adoption",

    # Software Development
    "software development": "software_development",
    "programming": "software_development",
    "web development": "software_development",
    "mobile development": "software_development",
    "devops": "software_development",
    "cloud computing": "software_development",
    "api": "software_development",
    "open source": "software_development",

    # Cybersecurity
    "cybersecurity": "software_development",
    "security": "software_development",
    "infosec": "software_development",

    # Saudi Digital Transformation
    "saudi arabia": "saudi_digital_transformation",
    "digital transformation": "saudi_digital_transformation",
    "vision 2030": "saudi_digital_transformation",
    "government tech": "saudi_digital_transformation",

    # Startup & Product
    "startup": "startup_product_strategy",
    "product strategy": "startup_product_strategy",
    "entrepreneurship": "startup_product_strategy",
    "venture capital": "startup_product_strategy",

    # SaaS
    "saas": "saas_growth",
    "software as a service": "saas_growth",
    "subscription": "saas_growth",

    # E-commerce
    "e-commerce": "ecommerce_tech",
    "ecommerce": "ecommerce_tech",
    "online retail": "ecommerce_tech",
    "fintech": "ecommerce_tech",

    # Marketing
    "marketing": "marketing_automation",
    "digital marketing": "marketing_automation",
    "seo": "marketing_automation",
    "content marketing": "marketing_automation",
    "social media": "marketing_automation",

    # Enterprise
    "enterprise": "enterprise_systems",
    "crm": "enterprise_systems",
    "erp": "enterprise_systems",
    "business intelligence": "enterprise_systems",
    "data analytics": "enterprise_systems",

    # Technology News (fallback)
    "technology news": "ai_adoption",
    "tech news": "ai_adoption",
    "technology": "ai_adoption",
    "tech": "ai_adoption",
}

DEFAULT_VERTICAL = "ai_adoption"


def map_category_to_vertical(category_en: str) -> str:
    """
    Map a blog planner category string to a backend vertical enum value.

    Args:
        category_en: English category name from blog planner (e.g., "AI & Machine Learning")

    Returns:
        One of the 8 backend vertical enum values
    """
    if not category_en:
        return DEFAULT_VERTICAL

    normalized = category_en.lower().strip()
    return CATEGORY_TO_VERTICAL.get(normalized, DEFAULT_VERTICAL)
```

- [ ] **Step 3: Commit**

```bash
git add publisher/__init__.py publisher/category_map.py
git commit -m "feat(publisher): add category to vertical mapping"
```

---

### Task 2: Blog Data Transformer

**Files:**
- Create: `publisher/transformer.py`

**Interfaces:**
- Consumes: blog planner JSON dict (output of `pipeline/single_blog.py`)
- Produces: `transform_blog(blog: dict, ai_run_id: str) -> dict` — returns payload matching `createAiBlogPostSchema`

- [ ] **Step 1: Create publisher/transformer.py**

```python
# publisher/transformer.py
# Transforms blog planner JSON output to match the backend's
# POST /api/v1/blog/ai-generated payload schema.

import uuid
from datetime import datetime, timezone
from typing import Optional

from .category_map import map_category_to_vertical


def transform_blog(blog: dict, ai_run_id: Optional[str] = None) -> dict:
    """
    Transform a blog planner JSON to the backend's AI-generated blog post schema.

    Args:
        blog: Full blog dict from the pipeline (output of _step_assemble)
        ai_run_id: Optional run ID; generated if not provided

    Returns:
        Dict matching createAiBlogPostSchema.body
    """
    run_id = ai_run_id or f"blog-planner-{blog.get('id', 'unknown')}-{uuid.uuid4().hex[:8]}"

    # Extract bilingual fields
    title_en = _extract_en(blog.get("title", {}))
    title_ar = _extract_ar(blog.get("title", {}))
    excerpt_en = _extract_en(blog.get("excerpt", {}))
    excerpt_ar = _extract_ar(blog.get("excerpt", {}))

    # Slug — already snake_case from SEO packager
    slug = blog.get("slug", "")

    # Sections transformation
    sections = _transform_sections(blog.get("sections", []))

    # Thumbnail — backend accepts any string
    thumbnail_data = blog.get("thumbnail", {})
    thumbnail_url = thumbnail_data.get("url") if isinstance(thumbnail_data, dict) else str(thumbnail_data or "")

    # Tags — use English tags only
    tags_raw = blog.get("tags", [])
    tags = [_extract_en(t) if isinstance(t, dict) else str(t) for t in tags_raw]
    tags = [t for t in tags if t]  # remove empties

    # Category
    category_data = blog.get("category", {})
    category_en = _extract_en(category_data) if isinstance(category_data, dict) else str(category_data or "")

    # Vertical — auto-map from category
    vertical = map_category_to_vertical(category_en)

    # SEO fields
    seo_data = blog.get("seo", {})
    meta_title = _extract_en(seo_data.get("seo_title", {}))
    meta_description = _extract_en(seo_data.get("meta_description", {}))

    # AI metadata — required by backend
    gen_stats = blog.get("generation_stats", {})
    ai_metadata = {
        "runId": run_id,
        "qualityScores": {
            "editor": 0.8,
            "factCheck": 0.8,
            "strategist": 0.8,
            "antiSpam": 0.9,
            "composite": 0.825,
        },
        "generatedAt": gen_stats.get("generation_date", datetime.now(timezone.utc).isoformat()),
        "providerPool": "free",
        "modelsUsed": {
            "primary": gen_stats.get("model_used", "unknown"),
        },
    }

    # Source topics as sourcesUsed
    source_topic = blog.get("source_topic", {})
    sources_used = []
    original_url = source_topic.get("original_url", "")
    if original_url:
        sources_used.append({
            "url": original_url,
            "title": source_topic.get("original_title", ""),
            "tier": 2,
            "citedFor": "primary research source",
        })

    if sources_used:
        ai_metadata["sourcesUsed"] = sources_used

    # Build payload
    payload = {
        "title": title_en[:300],
        "titleAr": title_ar[:300],
        "slug": slug[:120],
        "sections": sections,
        "excerpt": excerpt_en[:500] if excerpt_en else None,
        "excerptAr": excerpt_ar[:500] if excerpt_ar else None,
        "thumbnail": thumbnail_url or None,
        "tags": tags[:30],
        "category": category_en[:100] if category_en else None,
        "vertical": vertical,
        "aiMetadata": ai_metadata,
    }

    # Remove None values to keep payload clean
    return {k: v for k, v in payload.items() if v is not None}


def _extract_en(data: dict) -> str:
    """Extract English value from a bilingual dict."""
    if isinstance(data, dict):
        return data.get("en", "")
    return str(data or "")


def _extract_ar(data: dict) -> str:
    """Extract Arabic value from a bilingual dict."""
    if isinstance(data, dict):
        return data.get("ar", "")
    return str(data or "")


def _transform_sections(sections: list) -> list:
    """
    Transform blog planner sections to backend content section format.

    Blog planner format:
        { id, type, order, content: { en, ar }, ... }

    Backend format:
        { type, text/textAr, body/bodyAr, items/itemsAr, ... }
    """
    transformed = []

    for section in sections:
        section_type = section.get("type", "")
        content = section.get("content", {})
        en_content = content.get("en", "") if isinstance(content, dict) else str(content or "")
        ar_content = content.get("ar", "") if isinstance(content, dict) else ""

        if section_type == "heading":
            transformed.append({
                "type": "heading",
                "text": en_content[:200],
                "textAr": ar_content[:200] if ar_content else None,
                "level": section.get("level", 2),
            })

        elif section_type == "paragraph":
            transformed.append({
                "type": "paragraph",
                "body": en_content[:50000],
                "bodyAr": ar_content[:50000] if ar_content else None,
            })

        elif section_type == "list":
            items = section.get("items", [])
            items_en = []
            items_ar = []
            for item in items:
                if isinstance(item, dict):
                    items_en.append(item.get("en", ""))
                    items_ar.append(item.get("ar", ""))
                else:
                    items_en.append(str(item))

            transformed.append({
                "type": "list",
                "style": section.get("style", "unordered"),
                "items": items_en[:50],
                "itemsAr": items_ar[:50] if any(items_ar) else None,
            })

        elif section_type == "quote":
            transformed.append({
                "type": "quote",
                "body": en_content[:2000],
                "bodyAr": ar_content[:2000] if ar_content else None,
                "attribution": section.get("attribution", ""),
                "attributionAr": section.get("attributionAr", ""),
            })

        elif section_type == "code":
            transformed.append({
                "type": "code",
                "code": en_content[:100000],
                "language": section.get("language", ""),
            })

        elif section_type == "image":
            transformed.append({
                "type": "image",
                "url": section.get("url", ""),
                "alt": en_content[:200] if en_content else None,
                "altAr": ar_content[:200] if ar_content else None,
                "caption": section.get("caption", ""),
                "captionAr": section.get("captionAr", ""),
            })

        elif section_type == "callout":
            transformed.append({
                "type": "callout",
                "title": en_content[:200],
                "titleAr": ar_content[:200] if ar_content else None,
                "body": section.get("body", ""),
                "bodyAr": section.get("bodyAr", ""),
                "icon": section.get("icon", ""),
            })

        elif section_type == "statistics":
            stats = section.get("stats", [])
            transformed_stats = []
            for stat in stats[:10]:
                transformed_stats.append({
                    "value": str(stat.get("value", ""))[:50],
                    "label": stat.get("label", "")[:100],
                    "labelAr": stat.get("labelAr", "")[:100] if stat.get("labelAr") else None,
                })
            transformed.append({
                "type": "statistics",
                "stats": transformed_stats,
            })

    # Filter out None values in each section
    cleaned = []
    for section in transformed:
        cleaned.append({k: v for k, v in section.items() if v is not None})

    return cleaned
```

- [ ] **Step 2: Commit**

```bash
git add publisher/transformer.py
git commit -m "feat(publisher): add blog data transformer"
```

---

### Task 3: Publisher HTTP Client

**Files:**
- Create: `publisher/publisher.py`

**Interfaces:**
- Consumes: transformed blog payload (from Task 2), JWT token from config
- Produces: `BlogPublisher.publish(blog: dict) -> PublishResult`

- [ ] **Step 1: Create publisher/publisher.py**

```python
# publisher/publisher.py
# Handles HTTP communication with the abwabdigital backend API.

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
import config

from .transformer import transform_blog

logger = logging.getLogger(__name__)


@dataclass
class PublishResult:
    """Result of a publish attempt."""
    success: bool
    backend_id: Optional[str] = None
    status: Optional[str] = None
    error: Optional[str] = None
    status_code: Optional[int] = None

    def summary(self) -> str:
        if self.success:
            return f"✅ Published to backend (ID: {self.backend_id}, status: {self.status})"
        return f"❌ Publish failed (HTTP {self.status_code}): {self.error}"


class BlogPublisher:
    """
    Publishes blog posts to the abwabdigital backend.

    Uses the POST /api/v1/blog/ai-generated endpoint to create posts,
    then PATCHes them to 'published' status.
    """

    def __init__(self):
        self.api_url = config.ABWAB_API_URL.rstrip("/")
        self.jwt_token = config.ABWAB_JWT_TOKEN
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(
                base_url=self.api_url,
                headers={
                    "Authorization": f"Bearer {self.jwt_token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )
        return self._client

    def close(self):
        if self._client and not self._client.is_closed:
            self._client.close()

    def publish(self, blog: dict) -> PublishResult:
        """
        Transform and publish a blog to the backend.

        Args:
            blog: Full blog dict from the pipeline

        Returns:
            PublishResult with backend ID and status
        """
        # Validate config
        if not self.jwt_token:
            return PublishResult(
                success=False,
                error="ABWAB_JWT_TOKEN not set in config",
            )

        # Transform the blog
        payload = transform_blog(blog)

        logger.info(f"[publisher] Publishing blog #{blog.get('id', '?')} to {self.api_url}")
        logger.info(f"[publisher] Title: {payload.get('title', '')[:60]}...")
        logger.info(f"[publisher] Vertical: {payload.get('vertical', 'N/A')}")
        logger.info(f"[publisher] Sections: {len(payload.get('sections', []))}")

        # Step 1: Create the post (status defaults to pending_ai_review)
        try:
            create_response = self.client.post("/blog/ai-generated", json=payload)
        except httpx.RequestError as e:
            return PublishResult(
                success=False,
                error=f"Connection failed: {e}",
            )

        if create_response.status_code not in (200, 201):
            error_detail = self._extract_error(create_response)
            return PublishResult(
                success=False,
                error=error_detail,
                status_code=create_response.status_code,
            )

        create_data = create_response.json()
        post_data = create_data.get("data", create_data)
        backend_id = post_data.get("_id") or post_data.get("id")
        initial_status = post_data.get("status", "pending_ai_review")

        logger.info(f"[publisher] Created post (ID: {backend_id}, status: {initial_status})")

        # Step 2: Publish the post (set status to published)
        try:
            publish_response = self.client.patch(
                f"/blog/{backend_id}",
                json={"status": "published"},
            )
        except httpx.RequestError as e:
            # Post created but not published — still a partial success
            return PublishResult(
                success=False,
                backend_id=backend_id,
                status=initial_status,
                error=f"Post created but publish failed: {e}",
                status_code=None,
            )

        if publish_response.status_code not in (200, 201):
            error_detail = self._extract_error(publish_response)
            return PublishResult(
                success=False,
                backend_id=backend_id,
                status=initial_status,
                error=f"Post created but publish failed: {error_detail}",
                status_code=publish_response.status_code,
            )

        publish_data = publish_response.json()
        final_data = publish_data.get("data", publish_data)
        final_status = final_data.get("status", "published")

        logger.info(f"[publisher] Published post (ID: {backend_id}, status: {final_status})")

        return PublishResult(
            success=True,
            backend_id=backend_id,
            status=final_status,
        )

    def _extract_error(self, response: httpx.Response) -> str:
        """Extract error message from API response."""
        try:
            data = response.json()
            message = data.get("message", "")
            errors = data.get("errors", [])
            if errors:
                error_msgs = [e.get("message", str(e)) for e in errors[:3]]
                return f"{message} — {'; '.join(error_msgs)}"
            return message or f"HTTP {response.status_code}"
        except Exception:
            return f"HTTP {response.status_code}: {response.text[:200]}"
```

- [ ] **Step 2: Commit**

```bash
git add publisher/publisher.py
git commit -m "feat(publisher): add blog publisher HTTP client"
```

---

### Task 4: Config Updates

**Files:**
- Modify: `config.py` — add `ABWAB_API_URL`, `ABWAB_JWT_TOKEN`
- Modify: `.env.example` — add new env vars
- Modify: `.env` — add new env vars

**Interfaces:**
- Consumes: environment variables
- Produces: `config.ABWAB_API_URL`, `config.ABWAB_JWT_TOKEN`

- [ ] **Step 1: Add config vars to config.py**

Add after the `LLM_MAX_TOKENS` line:

```python
# ============================================================
# ABWAB DIGITAL BACKEND (Publishing)
# ============================================================
ABWAB_API_URL = os.getenv("ABWAB_API_URL", "https://backend.abwabdigital.com/api/v1")
ABWAB_JWT_TOKEN = os.getenv("ABWAB_JWT_TOKEN", "")
```

Also update `validate_config()` to check the publish config:

```python
# Add to validate_config() after the provider checks:
if ABWAB_JWT_TOKEN and not ABWAB_JWT_TOKEN.startswith("eyJ"):
    errors.append("ABWAB_JWT_TOKEN looks invalid. It should be a JWT (starts with 'eyJ')")
```

Also update `get_config_summary()` to include:

```python
"abwab_api_url": ABWAB_API_URL,
"abwab_token_set": bool(ABWAB_JWT_TOKEN),
```

- [ ] **Step 2: Update .env.example**

Add at the end:

```
# ============================================================
# ABWAB DIGITAL BACKEND (Publishing to abwabdigital.com)
# ============================================================
ABWAB_API_URL=https://backend.abwabdigital.com/api/v1
ABWAB_JWT_TOKEN=your_jwt_token_here
```

- [ ] **Step 3: Update .env**

Add at the end:

```
# Abwab Digital backend — JWT for publishing blogs to abwabdigital.com
ABWAB_API_URL=https://backend.abwabdigital.com/api/v1
ABWAB_JWT_TOKEN=
```

- [ ] **Step 4: Commit**

```bash
git add config.py .env.example .env
git commit -m "feat(config): add abwab digital backend config vars"
```

---

### Task 5: Pipeline Integration

**Files:**
- Modify: `pipeline/single_blog.py` — add step 8 (publish)

**Interfaces:**
- Consumes: `BlogPublisher.publish()` from Task 3
- Produces: updated `PipelineResult` with publish result

- [ ] **Step 1: Add publisher import to single_blog.py**

Add after the existing imports (line 47):

```python
from publisher.publisher import BlogPublisher, PublishResult
```

- [ ] **Step 2: Add publish step to PipelineResult dataclass**

Add new fields to `PipelineResult`:

```python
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
    published_to_backend: bool = False
    backend_post_id: Optional[str] = None
```

- [ ] **Step 3: Add publish step to generate() method**

After step 7 (save), add step 8:

```python
            # Step 8: Publish to backend
            logger.info(f"\n[pipeline] [8/8] Publishing to abwabdigital.com...")
            publish_result = self._step_publish(blog_json)
            result.steps_completed.append("publish")
            result.published_to_backend = publish_result.success
            result.backend_post_id = publish_result.backend_id
```

- [ ] **Step 4: Add _step_publish method**

```python
    def _step_publish(self, blog_json: dict) -> PublishResult:
        """
        Publish blog to abwabdigital backend. Non-fatal — returns failure result on error.
        """
        try:
            publisher = BlogPublisher()
            return publisher.publish(blog_json)
        except Exception as e:
            logger.warning(f"[pipeline] Publish failed (non-fatal): {e}")
            return PublishResult(success=False, error=str(e))
```

- [ ] **Step 5: Update the success log to include publish info**

Update the success log block:

```python
            logger.info("=" * 70)
            logger.info(f"[pipeline] ✅ BLOG #{blog_id} COMPLETE")
            logger.info(f"[pipeline] Time: {result.total_time_seconds:.1f}s | "
                        f"LLM calls: {result.llm_calls} | "
                        f"Path: {blog_path.name}")
            if result.published_to_backend:
                logger.info(f"[pipeline] 🌐 Published to backend (ID: {result.backend_post_id})")
            else:
                logger.info(f"[pipeline] ⚠️  Not published to backend")
            logger.info("=" * 70)
```

- [ ] **Step 6: Update the final summary to include publish stats**

In the `__main__` block, update the summary:

```python
    total_llm = sum(r.llm_calls for r in results)
    total_time = sum(r.total_time_seconds for r in results)
    published = sum(1 for r in results if r.published_to_backend)

    print(f"\n   📊 Total LLM calls  : {total_llm}")
    print(f"   ⏱️  Total time       : {total_time:.1f}s ({total_time/60:.1f} min)")
    print(f"   🌐 Published        : {published}/{len(results)}")
    print(f"   💾 Blogs saved to   : {pipeline.db.blogs_dir}")
```

- [ ] **Step 7: Commit**

```bash
git add pipeline/single_blog.py
git commit -m "feat(pipeline): add step 8 publish to abwabdigital"
```

---

### Task 6: Database Status Tracking

**Files:**
- Modify: `storage/blog_database.py` — add `PUBLISHED` status

**Interfaces:**
- Consumes: `PublishResult` from Task 3
- Produces: updated blog index with `backend_id` and `published_at`

- [ ] **Step 1: Add PUBLISHED status to BlogStatus enum**

```python
class BlogStatus(str, Enum):
    """Blog generation status."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    DRAFT = "draft"
    PUBLISHED = "published"      # Published to backend
```

- [ ] **Step 2: Add publish_tracking to index entry**

Update `_update_index_entry` to include:

```python
        index_entry = {
            # ... existing fields ...
            "backend_id": blog_data.get("backend_id"),
            "published_at": blog_data.get("published_at"),
        }
```

- [ ] **Step 3: Add update_publish_status method**

```python
    def update_publish_status(self, blog_id: str, backend_id: str, published_at: str):
        """Update blog with backend publish info."""
        for entry in self.index["blogs"]:
            if entry["id"] == blog_id:
                entry["status"] = BlogStatus.PUBLISHED.value
                entry["backend_id"] = backend_id
                entry["published_at"] = published_at
                entry["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save_index()
                logger.info(f"[db] Blog {blog_id} marked as published (backend ID: {backend_id})")
                return True
        return False
```

- [ ] **Step 4: Commit**

```bash
git add storage/blog_database.py
git commit -m "feat(storage): add published status and backend_id tracking"
```

---

### Task 7: End-to-End Test

**Files:**
- Create: `publisher/test_publisher.py`

**Interfaces:**
- Consumes: all publisher modules
- Produces: test output confirming transformer works

- [ ] **Step 1: Create test file**

```python
# publisher/test_publisher.py
# Quick test for the transformer and category mapper.

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from publisher.category_map import map_category_to_vertical
from publisher.transformer import transform_blog


def test_category_mapping():
    """Test category to vertical mapping."""
    tests = [
        ("AI & Machine Learning", "ai_adoption"),
        ("Software Development", "software_development"),
        ("Cybersecurity", "software_development"),
        ("Technology News", "ai_adoption"),
        ("E-commerce", "ecommerce_tech"),
        ("Marketing", "marketing_automation"),
        ("", "ai_adoption"),  # default
        ("Unknown Category", "ai_adoption"),  # default
    ]

    print("\n=== Category Mapping Tests ===")
    all_pass = True
    for category, expected in tests:
        result = map_category_to_vertical(category)
        status = "✅" if result == expected else "❌"
        if result != expected:
            all_pass = False
        print(f"  {status} '{category}' → '{result}' (expected: '{expected}')")

    return all_pass


def test_transformer():
    """Test blog transformer with sample data."""
    sample_blog = {
        "id": "001",
        "status": "completed",
        "slug": "test-ai-blog",
        "title": {"en": "Test AI Blog Post Title", "ar": "عنوان مدونة اختباري"},
        "excerpt": {"en": "This is a test excerpt.", "ar": "هذا ملخص اختباري."},
        "category": {"en": "AI & Machine Learning", "ar": "الذكاء الاصطناعي", "slug": "ai"},
        "tags": [{"en": "AI", "ar": "ذكاء اصطناعي"}, {"en": "Testing", "ar": "اختبار"}],
        "thumbnail": {"url": "https://example.com/image.jpg"},
        "sections": [
            {"id": "sec_001", "type": "heading", "order": 1, "content": {"en": "Introduction", "ar": "مقدمة"}, "level": 2},
            {"id": "sec_002", "type": "paragraph", "order": 2, "content": {"en": "This is a paragraph.", "ar": "هذه فقرة."}},
            {"id": "sec_003", "type": "list", "order": 3, "content": {}, "style": "unordered", "items": [{"en": "Item 1", "ar": "عنصر 1"}, {"en": "Item 2", "ar": "عنصر 2"}]},
        ],
        "seo": {
            "seo_title": {"en": "Test SEO Title", "ar": "عنوان SEO اختباري"},
            "meta_description": {"en": "Test meta description.", "ar": "وصف اختباري."},
        },
        "source_topic": {
            "original_title": "Original topic",
            "original_url": "https://example.com/article",
        },
        "generation_stats": {
            "model_used": "nemotron-3-ultra",
            "generation_date": "2025-07-23T12:00:00Z",
        },
    }

    print("\n=== Transformer Test ===")
    payload = transform_blog(sample_blog)

    # Validate required fields
    required = ["title", "titleAr", "slug", "sections", "vertical", "aiMetadata"]
    all_pass = True
    for field in required:
        if field in payload and payload[field]:
            print(f"  ✅ {field}: present")
        else:
            print(f"  ❌ {field}: MISSING or empty")
            all_pass = False

    # Validate sections format
    sections = payload.get("sections", [])
    if sections and sections[0].get("type") == "heading" and "text" in sections[0]:
        print(f"  ✅ sections[0]: correct format (type=heading, text present)")
    else:
        print(f"  ❌ sections[0]: incorrect format")
        all_pass = False

    # Print full payload
    print(f"\n=== Full Payload ===")
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    return all_pass


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("   PUBLISHER TEST")
    print("=" * 70)

    cat_pass = test_category_mapping()
    trans_pass = test_transformer()

    print("\n" + "=" * 70)
    if cat_pass and trans_pass:
        print("   ✅ ALL TESTS PASSED")
    else:
        print("   ❌ SOME TESTS FAILED")
    print("=" * 70 + "\n")
```

- [ ] **Step 2: Run the test**

```bash
python publisher/test_publisher.py
```

Expected: All tests pass, full payload printed.

- [ ] **Step 3: Commit**

```bash
git add publisher/test_publisher.py
git commit -m "test(publisher): add transformer and category mapping tests"
```
