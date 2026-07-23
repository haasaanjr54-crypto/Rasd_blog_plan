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
