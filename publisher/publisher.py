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
