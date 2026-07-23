# storage/topic_queue.py
# Manages a persistent queue of topics to convert into blogs
#
# Purpose:
# - Store scraped topics in a JSON file (survives crashes)
# - Track which topics are "pending" / "in_progress" / "completed" / "failed"
# - Support resuming after interruptions
# - Prevent duplicate blog generation
#
# File location: output/topic_queue.json
#
# Workflow:
#   1. Scrape topics → add to queue
#   2. Pipeline picks "pending" topic → marks "in_progress"
#   3. If success → marks "completed"
#   4. If failure → marks "failed" + saves error
#   5. Can retry failed topics later

import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from scrapers.base_scraper import Topic

logger = logging.getLogger(__name__)


# ============================================================
# TOPIC STATUS ENUM
# ============================================================
class TopicStatus(str, Enum):
    """Status of a topic in the queue."""
    PENDING = "pending"          # Waiting to be processed
    IN_PROGRESS = "in_progress"  # Currently generating blog
    COMPLETED = "completed"      # Blog generated successfully
    FAILED = "failed"            # Blog generation failed
    SKIPPED = "skipped"          # Manually skipped


# ============================================================
# TOPIC QUEUE
# ============================================================
class TopicQueue:
    """
    Persistent queue of topics to be turned into blogs.
    
    Uses a single JSON file: output/topic_queue.json
    """

    QUEUE_FILENAME = "topic_queue.json"

    def __init__(self, output_dir: Optional[Path] = None, target_count: int = 100):
        self.output_dir = output_dir or config.OUTPUT_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.queue_file = self.output_dir / self.QUEUE_FILENAME
        self.target_count = target_count

        self.data = self._load_or_create()

    # ==================================================================
    # LOAD / SAVE
    # ==================================================================
    def _load_or_create(self) -> dict:
        """Load queue from disk or create empty one."""
        if self.queue_file.exists():
            try:
                with open(self.queue_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                logger.info(
                    f"[queue] Loaded {len(data.get('topics', []))} topics from disk"
                )
                return data
            except Exception as e:
                logger.warning(f"[queue] Corrupt queue file, creating new: {e}")

        # Fresh queue
        return {
            "version": "1.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "target_count": self.target_count,
            "stats": {
                "total": 0,
                "pending": 0,
                "in_progress": 0,
                "completed": 0,
                "failed": 0,
                "skipped": 0,
            },
            "topics": [],
        }

    def _save(self):
        """Persist queue to disk."""
        self.data["last_updated"] = datetime.now(timezone.utc).isoformat()
        self._recompute_stats()

        try:
            with open(self.queue_file, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"[queue] Failed to save queue: {e}")
            raise

    def _recompute_stats(self):
        """Recalculate status counts."""
        stats = {
            "total": len(self.data["topics"]),
            "pending": 0,
            "in_progress": 0,
            "completed": 0,
            "failed": 0,
            "skipped": 0,
        }
        for topic in self.data["topics"]:
            status = topic.get("status", "pending")
            if status in stats:
                stats[status] += 1
        self.data["stats"] = stats

    # ==================================================================
    # ADD TOPICS
    # ==================================================================
    def add_topic(self, topic: Topic) -> bool:
        """
        Add a single scraped topic to the queue.
        
        Returns:
            True if added, False if duplicate (URL already in queue)
        """
        # Check for duplicates by URL
        if self._is_duplicate(topic.url):
            logger.debug(f"[queue] Skipping duplicate: {topic.title[:50]}")
            return False

        # Create queue entry
        entry = {
            "queue_id": str(uuid.uuid4())[:8],
            "status": TopicStatus.PENDING,
            "added_at": datetime.now(timezone.utc).isoformat(),
            "processed_at": None,
            "blog_id": None,     # Set when blog is generated
            "retry_count": 0,
            "last_error": None,
            
            # Topic data
            "title": topic.title,
            "url": topic.url,
            "source": topic.source,
            "score": topic.score,
            "timestamp": topic.timestamp,
            "description": topic.description,
            "tags": list(topic.tags) if topic.tags else [],
            "author": topic.author,
            "trend_score": getattr(topic, "trend_score", 0.0),
        }

        self.data["topics"].append(entry)
        self._save()
        return True

    def add_topics(self, topics: list[Topic]) -> tuple[int, int]:
        """
        Add multiple topics at once.
        
        Returns:
            (added_count, duplicate_count)
        """
        added = 0
        duplicates = 0

        for topic in topics:
            if self.add_topic(topic):
                added += 1
            else:
                duplicates += 1

        logger.info(
            f"[queue] Added {added} new topics ({duplicates} duplicates skipped)"
        )
        return added, duplicates

    def _is_duplicate(self, url: str) -> bool:
        """Check if URL already exists in queue."""
        if not url:
            return False
        for topic in self.data["topics"]:
            if topic.get("url") == url:
                return True
        return False

    # ==================================================================
    # GET TOPICS
    # ==================================================================
    def get_next_pending(self) -> Optional[dict]:
        """
        Get the next PENDING topic (highest trend_score first).
        Returns None if no pending topics.
        """
        pending = [
            t for t in self.data["topics"]
            if t.get("status") == TopicStatus.PENDING
        ]

        if not pending:
            return None

        # Sort by trend_score descending (best topics first)
        pending.sort(key=lambda t: t.get("trend_score", 0), reverse=True)

        return pending[0]

    def get_all_pending(self) -> list:
        """Return all pending topics sorted by trend_score."""
        pending = [
            t for t in self.data["topics"]
            if t.get("status") == TopicStatus.PENDING
        ]
        pending.sort(key=lambda t: t.get("trend_score", 0), reverse=True)
        return pending

    def get_all_by_status(self, status: str) -> list:
        """Get all topics with given status."""
        return [
            t for t in self.data["topics"]
            if t.get("status") == status
        ]

    def get_topic_by_id(self, queue_id: str) -> Optional[dict]:
        """Find topic by its queue_id."""
        for topic in self.data["topics"]:
            if topic.get("queue_id") == queue_id:
                return topic
        return None

    # ==================================================================
    # UPDATE STATUS
    # ==================================================================
    def mark_in_progress(self, queue_id: str) -> bool:
        """Mark topic as currently being processed."""
        return self._update_topic(queue_id, {
            "status": TopicStatus.IN_PROGRESS,
            "processed_at": datetime.now(timezone.utc).isoformat(),
        })

    def mark_completed(self, queue_id: str, blog_id: str) -> bool:
        """Mark topic as successfully completed."""
        return self._update_topic(queue_id, {
            "status": TopicStatus.COMPLETED,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "blog_id": blog_id,
            "last_error": None,
        })

    def mark_failed(self, queue_id: str, error: str) -> bool:
        """Mark topic as failed with error message."""
        topic = self.get_topic_by_id(queue_id)
        retry_count = (topic.get("retry_count", 0) + 1) if topic else 1

        return self._update_topic(queue_id, {
            "status": TopicStatus.FAILED,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "last_error": error[:500],
            "retry_count": retry_count,
        })

    def mark_skipped(self, queue_id: str, reason: str = "") -> bool:
        """Mark topic as manually skipped."""
        return self._update_topic(queue_id, {
            "status": TopicStatus.SKIPPED,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "last_error": f"Skipped: {reason}" if reason else "Skipped",
        })

    def reset_to_pending(self, queue_id: str) -> bool:
        """Reset a topic back to pending (useful for retrying failed)."""
        return self._update_topic(queue_id, {
            "status": TopicStatus.PENDING,
            "processed_at": None,
        })

    def _update_topic(self, queue_id: str, updates: dict) -> bool:
        """Apply updates to a topic entry."""
        for topic in self.data["topics"]:
            if topic.get("queue_id") == queue_id:
                # Convert enum to string if needed
                if "status" in updates and isinstance(updates["status"], TopicStatus):
                    updates["status"] = updates["status"].value
                topic.update(updates)
                self._save()
                return True
        return False

    # ==================================================================
    # QUEUE INSPECTION
    # ==================================================================
    def get_stats(self) -> dict:
        """Return queue statistics."""
        return {
            **self.data["stats"],
            "target_count": self.target_count,
            "progress_pct": (
                f"{(self.data['stats']['completed'] / self.target_count * 100):.1f}%"
                if self.target_count > 0 else "N/A"
            ),
            "remaining_to_target": max(
                0, self.target_count - self.data['stats']['completed']
            ),
        }

    def print_summary(self):
        """Pretty-print queue status."""
        stats = self.get_stats()
        print("\n" + "=" * 60)
        print(f"   TOPIC QUEUE — {self.queue_file}")
        print("=" * 60)
        print(f"   Target        : {stats['target_count']} blogs")
        print(f"   Total topics  : {stats['total']}")
        print(f"   ✓ Completed   : {stats['completed']}  ({stats['progress_pct']})")
        print(f"   🔄 In progress: {stats['in_progress']}")
        print(f"   ⏳ Pending    : {stats['pending']}")
        print(f"   ❌ Failed     : {stats['failed']}")
        print(f"   ⊘ Skipped    : {stats['skipped']}")
        print(f"   Remaining     : {stats['remaining_to_target']} to reach target")
        print("=" * 60 + "\n")

    def is_target_reached(self) -> bool:
        """Check if we've generated enough blogs."""
        return self.data["stats"]["completed"] >= self.target_count

    def has_pending(self) -> bool:
        """Check if there are pending topics."""
        return self.data["stats"]["pending"] > 0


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
    print("   TOPIC QUEUE — TEST RUN")
    print("=" * 70)

    # Create queue
    queue = TopicQueue(target_count=100)

    print(f"\n📄 Queue file: {queue.queue_file}")

    # Create some test topics
    test_topics = [
        Topic(
            title=f"Test Topic {i}",
            url=f"https://example.com/topic-{i}",
            source="test",
            score=100 - i * 10,
            description=f"Description for test topic {i}",
            tags=["test", f"topic-{i}"],
        )
        for i in range(1, 6)
    ]

    # Add trend scores
    for i, t in enumerate(test_topics):
        t.trend_score = 0.9 - (i * 0.1)

    # Add to queue
    print(f"\n➕ Adding 5 test topics...")
    added, dupes = queue.add_topics(test_topics)
    print(f"   Added: {added}, Duplicates: {dupes}")

    # Try adding same topics again — should all be duplicates
    print(f"\n➕ Adding same topics again (should all be duplicates)...")
    added, dupes = queue.add_topics(test_topics)
    print(f"   Added: {added}, Duplicates: {dupes}")

    queue.print_summary()

    # Test getting next pending
    print("🔍 Getting next pending (should be highest trend_score)...")
    next_topic = queue.get_next_pending()
    if next_topic:
        print(f"   Got: {next_topic['title']}")
        print(f"   Trend score: {next_topic['trend_score']}")
        print(f"   Queue ID: {next_topic['queue_id']}")

    # Simulate processing
    print(f"\n🔄 Marking as IN_PROGRESS...")
    queue.mark_in_progress(next_topic['queue_id'])

    print(f"\n✅ Marking as COMPLETED...")
    queue.mark_completed(next_topic['queue_id'], blog_id="001")

    # Check next pending changed
    next_topic2 = queue.get_next_pending()
    print(f"\n🔍 Next pending is now: {next_topic2['title']}")

    # Simulate failure
    print(f"\n❌ Marking as FAILED with error...")
    queue.mark_failed(next_topic2['queue_id'], "Rate limit exceeded")

    # Reset failed to pending (retry)
    print(f"\n🔄 Resetting failed → pending (retry logic)...")
    queue.reset_to_pending(next_topic2['queue_id'])

    # Final summary
    queue.print_summary()

    print("=" * 70)
    print("   ✅ Topic queue works!")
    print("=" * 70 + "\n")