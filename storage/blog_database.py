# storage/blog_database.py
# Manages storage of all generated blogs
#
# Structure created on disk:
#   output/
#   ├── blogs_index.json          ← Master list (all blogs metadata)
#   ├── database_export.json       ← Single-file export (all blogs full content)
#   ├── blogs/                     ← Individual blog files
#   │   ├── 001_slug.json
#   │   ├── 002_slug.json
#   │   └── ...
#   └── markdown/                  ← Optional raw markdown per blog
#       ├── 001_slug.md
#       └── ...
#
# Backend developer friendly:
# - Predictable file naming: {id_3digits}_{slug}.json
# - Master index for fast listing
# - Individual files for efficient loading
# - Full export for database import (MongoDB, Postgres, etc.)

import json
import logging
import sys
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
import config

logger = logging.getLogger(__name__)


# ============================================================
# STATUS ENUM
# ============================================================
class BlogStatus(str, Enum):
    """Blog generation status."""
    PENDING = "pending"          # In queue, not started
    IN_PROGRESS = "in_progress"  # Currently being generated
    COMPLETED = "completed"      # Successfully generated
    FAILED = "failed"            # Generation failed
    DRAFT = "draft"              # Generated but not published
    PUBLISHED = "published"      # Published to backend


# ============================================================
# DATABASE
# ============================================================
class BlogDatabase:
    """
    File-based database for managing all blogs.

    Layout:
      output/
        ├── blogs_index.json          (master list, small file)
        ├── database_export.json       (all blogs combined, for backend import)
        └── blogs/
            ├── 001_gpt-5-guide.json  (one file per blog)
            ├── 002_...json
            └── ...
    """

    INDEX_FILENAME = "blogs_index.json"
    EXPORT_FILENAME = "database_export.json"
    BLOGS_SUBDIR = "blogs"
    MARKDOWN_SUBDIR = "markdown"

    def __init__(self, output_dir: Optional[Path] = None):
        # Base output directory
        self.output_dir = output_dir or config.OUTPUT_DIR
        self.blogs_dir = self.output_dir / self.BLOGS_SUBDIR
        self.markdown_dir = self.output_dir / self.MARKDOWN_SUBDIR
        self.index_file = self.output_dir / self.INDEX_FILENAME
        self.export_file = self.output_dir / self.EXPORT_FILENAME

        # Create directories
        self.blogs_dir.mkdir(parents=True, exist_ok=True)
        self.markdown_dir.mkdir(parents=True, exist_ok=True)

        # Load or create the master index
        self.index = self._load_or_create_index()

    # ==================================================================
    # INDEX MANAGEMENT
    # ==================================================================
    def _load_or_create_index(self) -> dict:
        """Load master index from disk, or create empty one."""
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"[db] Corrupt index, creating new: {e}")

        # Create fresh index
        return {
            "database_version": "1.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "stats": {
                "total": 0,
                "completed": 0,
                "failed": 0,
                "pending": 0,
                "in_progress": 0,
                "draft": 0,
                "published": 0,
            },
            "blogs": [],
        }

    def _save_index(self):
        """Save master index to disk."""
        self.index["last_updated"] = datetime.now(timezone.utc).isoformat()
        self._recompute_stats()

        try:
            with open(self.index_file, "w", encoding="utf-8") as f:
                json.dump(self.index, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"[db] Failed to save index: {e}")
            raise

    def _recompute_stats(self):
        """Recalculate blog counts by status."""
        stats = {
            "total": len(self.index["blogs"]),
            "completed": 0,
            "failed": 0,
            "pending": 0,
            "in_progress": 0,
            "draft": 0,
            "published": 0,
        }

        for blog in self.index["blogs"]:
            status = blog.get("status", "pending")
            if status in stats:
                stats[status] += 1

        self.index["stats"] = stats

    # ==================================================================
    # BLOG CRUD OPERATIONS
    # ==================================================================
    def get_next_blog_id(self) -> str:
        """
        Get next available blog ID (zero-padded 3 digits).
        e.g., "001", "002", "003"
        """
        if not self.index["blogs"]:
            return "001"

        # Find highest existing ID
        max_id = 0
        for blog in self.index["blogs"]:
            try:
                blog_id_int = int(blog["id"])
                max_id = max(max_id, blog_id_int)
            except (ValueError, KeyError):
                continue

        return f"{max_id + 1:03d}"

    def save_blog(self, blog_data: dict) -> Path:
        """
        Save a complete blog to storage.

        Args:
            blog_data: Full blog dict (matches our schema)

        Returns:
            Path to the saved blog file
        """
        blog_id = blog_data.get("id")
        if not blog_id:
            raise ValueError("Blog data must have 'id' field")

        slug = blog_data.get("slug", "untitled")

        # Build filename: 001_slug.json
        filename = f"{blog_id}_{slug}.json"
        filepath = self.blogs_dir / filename

        # Save the blog file
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(blog_data, f, indent=2, ensure_ascii=False)
            logger.info(f"[db] 💾 Saved blog {blog_id} to {filename}")
        except Exception as e:
            logger.error(f"[db] Failed to save blog {blog_id}: {e}")
            raise

        # Update the master index
        self._update_index_entry(blog_data, str(filepath.relative_to(self.output_dir)))

        return filepath

    def _update_index_entry(self, blog_data: dict, file_path: str):
        """Add or update entry in master index."""
        blog_id = blog_data["id"]

        # Build lightweight index entry (no full content)
        index_entry = {
            "id": blog_id,
            "status": blog_data.get("status", "completed"),
            "title_en": blog_data.get("title", {}).get("en", "")[:100],
            "title_ar": blog_data.get("title", {}).get("ar", "")[:100],
            "slug": blog_data.get("slug", ""),
            "category_en": blog_data.get("category", {}).get("en", ""),
            "focus_keyword": blog_data.get("seo", {}).get("focus_keyword", {}).get("en", ""),
            "file_path": file_path,
            "created_at": blog_data.get("meta", {}).get("created_at", ""),
            "updated_at": blog_data.get("meta", {}).get("updated_at", ""),
            "word_count_en": blog_data.get("stats", {}).get("word_count_en", 0),
            "trend_score": blog_data.get("source_topic", {}).get("trend_score", 0),
            "has_image": bool(blog_data.get("thumbnail", {}).get("url")),
            "backend_id": blog_data.get("backend_id"),
            "published_at": blog_data.get("published_at"),
        }

        # Check if this ID already exists in index
        for i, existing in enumerate(self.index["blogs"]):
            if existing["id"] == blog_id:
                self.index["blogs"][i] = index_entry
                self._save_index()
                return

        # Not found — add new entry
        self.index["blogs"].append(index_entry)
        self._save_index()

    def load_blog(self, blog_id: str) -> Optional[dict]:
        """Load a specific blog by ID."""
        # Find in index
        for entry in self.index["blogs"]:
            if entry["id"] == blog_id:
                filepath = self.output_dir / entry["file_path"]
                if filepath.exists():
                    try:
                        with open(filepath, "r", encoding="utf-8") as f:
                            return json.load(f)
                    except Exception as e:
                        logger.error(f"[db] Failed to load blog {blog_id}: {e}")
                        return None

        return None

    def get_all_blogs_summary(self) -> list:
        """Get lightweight summary of all blogs (from index)."""
        return self.index["blogs"]

    def get_blogs_by_status(self, status: str) -> list:
        """Get blogs filtered by status."""
        return [
            blog for blog in self.index["blogs"]
            if blog.get("status") == status
        ]

    def update_status(self, blog_id: str, new_status, error: str = ""):
        """Update the status of a blog."""
        # Convert enum to string if needed
        if isinstance(new_status, BlogStatus):
            new_status = new_status.value
        else:
            new_status = str(new_status)
        
        for entry in self.index["blogs"]:
            if entry["id"] == blog_id:
                entry["status"] = new_status
                entry["updated_at"] = datetime.now(timezone.utc).isoformat()
                if error:
                    entry["last_error"] = error[:200]
                self._save_index()
                logger.info(f"[db] Updated blog {blog_id} status → {new_status}")
                return True
        return False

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

    def create_placeholder(self, blog_id: str, source_topic: dict) -> None:
        """
        Create a placeholder entry for a pending blog.
        Used when queueing topics before actual generation.
        """
        placeholder = {
            "id": blog_id,
            "status": BlogStatus.PENDING,
            "title_en": source_topic.get("title", "")[:100],
            "title_ar": "",
            "slug": "",
            "category_en": "",
            "focus_keyword": "",
            "file_path": "",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "word_count_en": 0,
            "trend_score": source_topic.get("trend_score", 0),
            "has_image": False,
            "source_topic": {
                "title": source_topic.get("title", ""),
                "url": source_topic.get("url", ""),
                "sources": source_topic.get("sources", []),
            },
        }

        # Check if already exists
        for existing in self.index["blogs"]:
            if existing["id"] == blog_id:
                return    # already exists

        self.index["blogs"].append(placeholder)
        self._save_index()

    # ==================================================================
    # EXPORTS FOR BACKEND
    # ==================================================================
    def save_markdown(self, blog_id: str, slug: str, markdown_content: str) -> Path:
        """
        Save blog as raw markdown file (optional).
        Useful for humans to edit or import into other systems.
        """
        filename = f"{blog_id}_{slug}.md"
        filepath = self.markdown_dir / filename

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(markdown_content)
            logger.info(f"[db] 📝 Saved markdown to {filename}")
            return filepath
        except Exception as e:
            logger.error(f"[db] Failed to save markdown: {e}")
            raise

    def export_all(self) -> Path:
        """
        Export all completed blogs into single JSON file.
        Ready for backend developer to import into MongoDB / PostgreSQL.
        """
        logger.info(f"[db] Exporting all blogs...")

        all_blogs = []
        for entry in self.index["blogs"]:
            if entry.get("status") != BlogStatus.COMPLETED:
                continue    # skip failed/pending blogs

            blog = self.load_blog(entry["id"])
            if blog:
                all_blogs.append(blog)

        export = {
            "export_version": "1.0",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "generator": "blog-planner-agent-v1",
            "total_blogs": len(all_blogs),
            "index_stats": self.index["stats"],
            "categories_used": self._get_categories_used(all_blogs),
            "blogs": all_blogs,
        }

        try:
            with open(self.export_file, "w", encoding="utf-8") as f:
                json.dump(export, f, indent=2, ensure_ascii=False)
            logger.info(
                f"[db] ✓ Exported {len(all_blogs)} blogs to {self.export_file}"
            )
            return self.export_file
        except Exception as e:
            logger.error(f"[db] Export failed: {e}")
            raise

    def _get_categories_used(self, blogs: list) -> dict:
        """Count how many blogs per category."""
        counts = {}
        for blog in blogs:
            cat = blog.get("category", {}).get("en", "Unknown")
            counts[cat] = counts.get(cat, 0) + 1
        return counts

    # ==================================================================
    # STATS & UTILITIES
    # ==================================================================
    def get_stats(self) -> dict:
        """Return current database statistics."""
        return {
            "total": self.index["stats"]["total"],
            "completed": self.index["stats"]["completed"],
            "failed": self.index["stats"]["failed"],
            "pending": self.index["stats"]["pending"],
            "in_progress": self.index["stats"]["in_progress"],
            "output_dir": str(self.output_dir),
            "index_file": str(self.index_file),
        }

    def print_summary(self):
        """Print database summary to console."""
        stats = self.get_stats()
        print("\n" + "=" * 60)
        print(f"   BLOG DATABASE — {stats['output_dir']}")
        print("=" * 60)
        print(f"   Total blogs   : {stats['total']}")
        print(f"   Completed     : {stats['completed']} ✓")
        print(f"   Pending       : {stats['pending']} ⏳")
        print(f"   In progress   : {stats['in_progress']} 🔄")
        print(f"   Failed        : {stats['failed']} ❌")
        print("=" * 60 + "\n")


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
    print("   BLOG DATABASE — TEST RUN")
    print("=" * 70)

    # Create database
    db = BlogDatabase()

    print(f"\n📁 Output dir: {db.output_dir}")
    print(f"📁 Blogs dir  : {db.blogs_dir}")
    print(f"📄 Index file : {db.index_file}")

    # Get next ID
    next_id = db.get_next_blog_id()
    print(f"\n🆔 Next blog ID: {next_id}")

    # Create a test blog (minimal structure)
    print(f"\n📝 Creating test blog with ID '{next_id}'...")

    test_blog = {
        "id": next_id,
        "status": "completed",
        "version": "1.0",

        "meta": {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "published_at": None,
            "views": 0,
        },

        "publisher": "Blog Planner Agent",
        "blog_link": None,

        "title": {
            "en": "Test Blog — Storage System Works",
            "ar": "مدونة اختبار — نظام التخزين يعمل",
        },
        "excerpt": {
            "en": "This is a test blog to verify our storage works.",
            "ar": "هذه مدونة اختبار للتحقق من عمل التخزين لدينا.",
        },
        "slug": "test-storage-system",

        "category": {
            "en": "Technology News",
            "ar": "أخبار التقنية",
            "slug": "technology-news",
        },

        "tags": [
            {"en": "Test", "ar": "اختبار"},
            {"en": "Storage", "ar": "تخزين"},
        ],

        "thumbnail": {
            "url": "https://images.unsplash.com/photo-test",
            "thumbnail_url": "https://images.unsplash.com/photo-test?w=400",
            "search_keyword": "test",
            "alt_text": {"en": "Test image", "ar": "صورة اختبار"},
            "credit": {"photographer": "Test User", "source": "Unsplash"},
        },

        "sections": [
            {
                "id": "sec_001",
                "type": "paragraph",
                "order": 1,
                "content": {"en": "Test paragraph.", "ar": "فقرة اختبار."},
            }
        ],

        "source_topic": {
            "original_title": "Test topic",
            "trend_score": 0.5,
        },

        "seo": {
            "seo_title": {"en": "Test Blog SEO Title", "ar": "عنوان SEO اختبار"},
            "meta_description": {"en": "Test description.", "ar": "وصف اختبار."},
            "focus_keyword": {"en": "test", "ar": "اختبار"},
        },

        "stats": {
            "word_count_en": 50,
            "word_count_ar": 40,
            "reading_time_minutes": 1,
            "sections_count": 1,
        },

        "generation_stats": {
            "llm_calls": 0,
            "unsplash_calls": 0,
            "generation_time_seconds": 0,
        },
    }

    # Save it
    filepath = db.save_blog(test_blog)
    print(f"\n💾 Saved to: {filepath}")

    # Load it back
    loaded = db.load_blog(next_id)
    if loaded:
        print(f"\n✅ Load test passed!")
        print(f"   Title: {loaded['title']['en']}")
    else:
        print(f"\n❌ Load test FAILED!")

    # Show all blogs summary
    print(f"\n📋 All blogs in database:")
    for blog in db.get_all_blogs_summary():
        print(f"   #{blog['id']} [{blog['status']}] {blog['title_en'][:50]}")

    # Test status update
    print(f"\n🔄 Testing status update...")
    db.update_status(next_id, BlogStatus.DRAFT)
    updated = db.load_blog(next_id)
    print(f"   Status updated in index (blog file unchanged)")

    # Export test
    print(f"\n📦 Testing export...")
    export_path = db.export_all()
    print(f"   Exported to: {export_path}")

    # Print summary
    db.print_summary()

    print("=" * 70)
    print("   ✅ Blog database works!")
    print("=" * 70 + "\n")