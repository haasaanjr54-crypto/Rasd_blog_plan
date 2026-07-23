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
