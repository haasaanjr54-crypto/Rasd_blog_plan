# writer/translator.py
# Translates the entire blog (sections + metadata) from English to Arabic
#
# Uses a SINGLE LLM call to translate everything at once:
#   - Title
#   - Excerpt
#   - All section content
#   - SEO metadata
#   - Tags
#
# Features:
# - max_tokens=8000 to prevent truncation
# - English fallback if translation fails (never crashes pipeline)
# - Preserves section IDs, code, and structure

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from llm.provider_factory import get_llm_client
from llm.base_client import LLMError

logger = logging.getLogger(__name__)


class Translator:
    """
    Translates blog content from English to Arabic.
    
    Handles the section-based structure while preserving:
    - Section IDs and types
    - Order
    - Code (never translated — code is universal)
    - HTML/markdown formatting
    """

    SYSTEM_PROMPT = """You are a professional English-to-Arabic translator \
specialized in technology and software content.

Your job is to translate blog content accurately while:
- Preserving technical accuracy
- Using natural, fluent Arabic (Modern Standard Arabic)
- Keeping brand names in English (e.g., "OpenAI", "Python", "GitHub")
- Keeping code snippets UNCHANGED (never translate code)
- Preserving the structure exactly
- Using proper Arabic punctuation (، ؛ ؟)

TRANSLATION RULES:
- Brand names, product names, and code: KEEP IN ENGLISH
- Technical terms: use commonly accepted Arabic translations
- Numbers: keep in Arabic-Indic numerals or Western numerals (be consistent)
- URLs: never translate
- The MEANING must be preserved, not literal word-for-word

OUTPUT FORMAT:
- Return ONLY valid JSON
- No markdown code fences
- Same structure as input, just Arabic content
- Start with { and end with }"""

    def __init__(self):
        self.llm = get_llm_client()

    # ==================================================================
    # MAIN TRANSLATE METHOD (with fallback)
    # ==================================================================
    def translate_blog(
        self,
        title: str,
        excerpt: str,
        sections: list,
        seo: dict,
        tags: list,
        category: str,
    ) -> dict:
        """
        Translate all English content to Arabic in one LLM call.
        
        Now with graceful fallback:
        - If truncation/parse error → build fallback with English content
        - Never fails completely
        """
        logger.info(f"[translator] Translating blog to Arabic...")

        user_prompt = self._build_prompt(
            title, excerpt, sections, seo, tags, category
        )

        try:
            result = self.llm.complete_json(
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=8000,
                temperature=0.3,
                task_name="Arabic Translation",
            )
        except LLMError as e:
            # Translation failed — use English as fallback
            logger.warning(
                f"[translator] ⚠️  Translation failed, using English fallback: {e}"
            )
            result = self._build_english_fallback(
                title, excerpt, sections, seo, tags, category
            )

        # Validate the response
        result = self._validate(result, sections, tags)

        logger.info(f"[translator] ✓ Translation complete")
        return result

    # ==================================================================
    # PROMPT BUILDER
    # ==================================================================
    def _build_prompt(
        self,
        title: str,
        excerpt: str,
        sections: list,
        seo: dict,
        tags: list,
        category: str,
    ) -> str:
        """Build the translation prompt with all English content."""

        # Prepare sections for translation
        # We only include TRANSLATABLE fields (skip code, IDs, etc.)
        sections_to_translate = []
        for section in sections:
            item = {
                "id": section["id"],
                "type": section["type"],
            }

            if section["type"] in ["heading", "paragraph"]:
                item["content"] = section.get("content", "")
            elif section["type"] == "list":
                item["items"] = section.get("items", [])
            elif section["type"] == "quote":
                item["content"] = section.get("content", "")
                item["attribution"] = section.get("attribution", "")
            elif section["type"] == "code":
                # DON'T translate the code itself, only the caption
                item["caption"] = section.get("caption", "")

            sections_to_translate.append(item)

        # Format sections as JSON for the prompt
        sections_json = json.dumps(sections_to_translate, indent=2, ensure_ascii=False)

        prompt = f"""Translate this English blog content to Arabic.

═══════════════════════════════════════
INPUT (English):
═══════════════════════════════════════

TITLE: {title}

EXCERPT: {excerpt}

CATEGORY: {category}

TAGS: {json.dumps(tags, ensure_ascii=False)}

SEO METADATA:
  seo_title: {seo.get('seo_title', '')}
  meta_description: {seo.get('meta_description', '')}
  focus_keyword: {seo.get('focus_keyword', '')}
  secondary_keywords: {json.dumps(seo.get('secondary_keywords', []), ensure_ascii=False)}

SECTIONS TO TRANSLATE:
{sections_json}

═══════════════════════════════════════
OUTPUT (Arabic) — Return this JSON:
═══════════════════════════════════════

{{
  "title_ar": "العنوان بالعربية",
  "excerpt_ar": "الملخص بالعربية",
  "category_ar": "الفئة بالعربية",
  "tags_ar": ["وسم1", "وسم2", "وسم3"],
  "seo_ar": {{
    "seo_title": "عنوان SEO بالعربية",
    "meta_description": "وصف الميتا بالعربية",
    "focus_keyword": "الكلمة المفتاحية الرئيسية",
    "secondary_keywords": ["كلمة1", "كلمة2", "كلمة3"]
  }},
  "sections_ar": [
    {{
      "id": "sec_001",
      "type": "heading",
      "content": "العنوان الفرعي المترجم"
    }},
    {{
      "id": "sec_002",
      "type": "paragraph",
      "content": "محتوى الفقرة المترجم..."
    }},
    {{
      "id": "sec_003",
      "type": "list",
      "items": ["العنصر الأول", "العنصر الثاني", "العنصر الثالث"]
    }},
    {{
      "id": "sec_004",
      "type": "quote",
      "content": "الاقتباس المترجم",
      "attribution": "اسم الشخص، الشركة"
    }},
    {{
      "id": "sec_005",
      "type": "code",
      "caption": "شرح الكود المترجم"
    }}
  ]
}}

CRITICAL:
- Keep the SAME section IDs and types
- Translate only the text fields (content, items, caption, attribution)
- For "code" sections: translate ONLY the caption, NOT the code
- Keep brand names in English (OpenAI, Python, LangChain, etc.)
- Use natural Modern Standard Arabic
- Match the meaning, not literal word translation
- Return ONLY the JSON object"""

        return prompt

    # ==================================================================
    # ENGLISH FALLBACK (used if translation fails)
    # ==================================================================
    def _build_english_fallback(
        self,
        title: str,
        excerpt: str,
        sections: list,
        seo: dict,
        tags: list,
        category: str,
    ) -> dict:
        """
        Build a fallback response using English content.
        Used when translation fails — better than crashing.
        """
        # Prepare sections in Arabic format (with English content as fallback)
        sections_ar = []
        for section in sections:
            sec_ar = {
                "id": section["id"],
                "type": section["type"],
            }

            if section["type"] in ["heading", "paragraph"]:
                sec_ar["content"] = section.get("content", "")
            elif section["type"] == "list":
                sec_ar["items"] = section.get("items", [])
            elif section["type"] == "quote":
                sec_ar["content"] = section.get("content", "")
                sec_ar["attribution"] = section.get("attribution", "")
            elif section["type"] == "code":
                sec_ar["caption"] = section.get("caption", "")

            sections_ar.append(sec_ar)

        return {
            "title_ar": title,            # Use English as fallback
            "excerpt_ar": excerpt,
            "category_ar": category,
            "tags_ar": list(tags),
            "seo_ar": {
                "seo_title": seo.get("seo_title", ""),
                "meta_description": seo.get("meta_description", ""),
                "focus_keyword": seo.get("focus_keyword", ""),
                "secondary_keywords": seo.get("secondary_keywords", []),
            },
            "sections_ar": sections_ar,
            "_translation_failed": True,   # Flag so we can retry later
        }

    # ==================================================================
    # VALIDATION
    # ==================================================================
    def _validate(self, result: dict, original_sections: list, original_tags: list) -> dict:
        """Ensure translation has all required fields."""

        # Ensure all top-level fields exist
        defaults = {
            "title_ar": "",
            "excerpt_ar": "",
            "category_ar": "",
            "tags_ar": [],
            "seo_ar": {},
            "sections_ar": [],
        }

        for key, default in defaults.items():
            if key not in result:
                logger.warning(f"[translator] Missing '{key}' — using empty default")
                result[key] = default

        # Ensure tags_ar has same count as original tags
        if len(result["tags_ar"]) < len(original_tags):
            logger.warning(
                f"[translator] Only {len(result['tags_ar'])} tag translations "
                f"for {len(original_tags)} tags"
            )
            # Pad with English tags if needed
            while len(result["tags_ar"]) < len(original_tags):
                result["tags_ar"].append(original_tags[len(result["tags_ar"])])

        # Ensure sections match by ID
        translated_by_id = {
            sec.get("id"): sec for sec in result.get("sections_ar", [])
        }

        clean_sections_ar = []
        for orig_section in original_sections:
            sid = orig_section["id"]
            translated = translated_by_id.get(sid, {})

            if not translated:
                logger.warning(f"[translator] No translation for section {sid} — using English")
                # Fallback: use English content
                translated = {
                    "id": sid,
                    "type": orig_section["type"],
                }
                if orig_section["type"] in ["heading", "paragraph", "quote"]:
                    translated["content"] = orig_section.get("content", "")
                elif orig_section["type"] == "list":
                    translated["items"] = orig_section.get("items", [])
                elif orig_section["type"] == "code":
                    translated["caption"] = orig_section.get("caption", "")

                if orig_section["type"] == "quote":
                    translated["attribution"] = orig_section.get("attribution", "")

            clean_sections_ar.append(translated)

        result["sections_ar"] = clean_sections_ar

        return result

    # ==================================================================
    # MERGE INTO BILINGUAL STRUCTURE
    # ==================================================================
    def merge_bilingual(self, english: dict, arabic: dict) -> dict:
        """
        Merge English + Arabic into bilingual structure.
        
        Args:
            english: Dict with English fields (title, excerpt, sections, seo, tags, category)
            arabic: Output from translate_blog()
        
        Returns:
            Bilingual dict where each field has "en" and "ar" versions
        """
        # Merge title
        title_bilingual = {
            "en": english.get("title", ""),
            "ar": arabic.get("title_ar", ""),
        }

        # Merge excerpt
        excerpt_bilingual = {
            "en": english.get("excerpt", ""),
            "ar": arabic.get("excerpt_ar", ""),
        }

        # Merge category
        category_bilingual = {
            "en": english.get("category", ""),
            "ar": arabic.get("category_ar", ""),
        }

        # Merge tags (list of {en, ar} pairs)
        en_tags = english.get("tags", [])
        ar_tags = arabic.get("tags_ar", [])
        tags_bilingual = []
        for i, en_tag in enumerate(en_tags):
            ar_tag = ar_tags[i] if i < len(ar_tags) else en_tag
            tags_bilingual.append({"en": en_tag, "ar": ar_tag})

        # Merge SEO
        en_seo = english.get("seo", {})
        ar_seo = arabic.get("seo_ar", {})
        seo_bilingual = {
            "seo_title": {
                "en": en_seo.get("seo_title", ""),
                "ar": ar_seo.get("seo_title", ""),
            },
            "meta_description": {
                "en": en_seo.get("meta_description", ""),
                "ar": ar_seo.get("meta_description", ""),
            },
            "focus_keyword": {
                "en": en_seo.get("focus_keyword", ""),
                "ar": ar_seo.get("focus_keyword", ""),
            },
            "secondary_keywords": {
                "en": en_seo.get("secondary_keywords", []),
                "ar": ar_seo.get("secondary_keywords", []),
            },
        }

        # Merge sections
        en_sections = english.get("sections", [])
        ar_sections_by_id = {s["id"]: s for s in arabic.get("sections_ar", [])}

        sections_bilingual = []
        for en_sec in en_sections:
            sid = en_sec["id"]
            ar_sec = ar_sections_by_id.get(sid, {})

            bilingual_sec = {
                "id": sid,
                "type": en_sec["type"],
                "order": en_sec["order"],
            }

            if en_sec["type"] == "heading":
                bilingual_sec["level"] = en_sec.get("level", 2)
                bilingual_sec["content"] = {
                    "en": en_sec.get("content", ""),
                    "ar": ar_sec.get("content", en_sec.get("content", "")),
                }

            elif en_sec["type"] == "paragraph":
                bilingual_sec["content"] = {
                    "en": en_sec.get("content", ""),
                    "ar": ar_sec.get("content", en_sec.get("content", "")),
                }

            elif en_sec["type"] == "list":
                bilingual_sec["list_style"] = en_sec.get("list_style", "unordered")
                en_items = en_sec.get("items", [])
                ar_items = ar_sec.get("items", [])
                bilingual_items = []
                for i, en_item in enumerate(en_items):
                    ar_item = ar_items[i] if i < len(ar_items) else en_item
                    bilingual_items.append({"en": en_item, "ar": ar_item})
                bilingual_sec["items"] = bilingual_items

            elif en_sec["type"] == "quote":
                bilingual_sec["content"] = {
                    "en": en_sec.get("content", ""),
                    "ar": ar_sec.get("content", en_sec.get("content", "")),
                }
                bilingual_sec["attribution"] = {
                    "en": en_sec.get("attribution", ""),
                    "ar": ar_sec.get("attribution", en_sec.get("attribution", "")),
                }

            elif en_sec["type"] == "code":
                # Code is NOT translated
                bilingual_sec["language"] = en_sec.get("language", "python")
                bilingual_sec["code"] = en_sec.get("code", "")
                bilingual_sec["caption"] = {
                    "en": en_sec.get("caption", ""),
                    "ar": ar_sec.get("caption", en_sec.get("caption", "")),
                }

            sections_bilingual.append(bilingual_sec)

        return {
            "title": title_bilingual,
            "excerpt": excerpt_bilingual,
            "category": category_bilingual,
            "tags": tags_bilingual,
            "seo": seo_bilingual,
            "sections": sections_bilingual,
        }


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
    print("   TRANSLATOR — TEST RUN")
    print("=" * 70)

    # Load previous test outputs
    outline_file = Path("test_outline_output.json")
    blog_file = Path("test_blog_output.json")
    seo_file = Path("test_seo_output.json")

    if not all(f.exists() for f in [outline_file, blog_file, seo_file]):
        print(f"\n❌ Missing test files.")
        print(f"   Files needed: test_outline_output.json, test_blog_output.json, test_seo_output.json")
        sys.exit(1)

    with open(outline_file, "r", encoding="utf-8") as f:
        outline = json.load(f)
    with open(blog_file, "r", encoding="utf-8") as f:
        blog_data = json.load(f)
    with open(seo_file, "r", encoding="utf-8") as f:
        seo = json.load(f)

    print(f"\n📌 Blog title (EN): {outline.get('title', 'N/A')}")
    print(f"\n🌐 Translating to Arabic (takes 30-60 seconds)...\n")

    translator = Translator()

    try:
        # Translate
        arabic = translator.translate_blog(
            title=outline["title"],
            excerpt=blog_data["excerpt"],
            sections=blog_data["sections"],
            seo=seo,
            tags=seo["tags"],
            category=seo["category"],
        )

        # Merge into bilingual structure
        english_data = {
            "title": outline["title"],
            "excerpt": blog_data["excerpt"],
            "sections": blog_data["sections"],
            "seo": seo,
            "tags": seo["tags"],
            "category": seo["category"],
        }
        bilingual = translator.merge_bilingual(english_data, arabic)

        print("\n" + "=" * 70)
        print("   BILINGUAL OUTPUT")
        print("=" * 70)

        print(f"\n📌 TITLE:")
        print(f"   EN: {bilingual['title']['en'][:70]}")
        print(f"   AR: {bilingual['title']['ar'][:70]}")

        print(f"\n📝 EXCERPT:")
        print(f"   EN: {bilingual['excerpt']['en'][:100]}...")
        print(f"   AR: {bilingual['excerpt']['ar'][:100]}...")

        print(f"\n📂 CATEGORY:")
        print(f"   EN: {bilingual['category']['en']}")
        print(f"   AR: {bilingual['category']['ar']}")

        print(f"\n🏷️  TAGS ({len(bilingual['tags'])}):")
        for tag in bilingual['tags'][:3]:
            print(f"   {tag['en']}  →  {tag['ar']}")

        print(f"\n🎯 SEO:")
        print(f"   EN Title: {bilingual['seo']['seo_title']['en'][:60]}")
        print(f"   AR Title: {bilingual['seo']['seo_title']['ar'][:60]}")

        # Save output
        output_file = Path("test_bilingual_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(bilingual, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Bilingual data saved to: {output_file}")

        print("\n" + "=" * 70)
        print("   ✅ Translation complete!")
        print("=" * 70 + "\n")

    except LLMError as e:
        print(f"\n❌ LLM Error: {e}")
        sys.exit(1)