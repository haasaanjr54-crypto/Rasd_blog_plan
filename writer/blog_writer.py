# writer/blog_writer.py
# Generates the full blog content as structured SECTIONS
# 
# Takes an outline and creates:
#   - Sections array with typed content (heading, paragraph, quote, list, code)
#   - Each section matches your Figma design's supported types
#   - English content only (translator.py handles Arabic)
#
# Section types generated:
#   - heading   (H2/H3 titles)
#   - paragraph (body text)
#   - list      (bullet/numbered lists)
#   - quote     (blockquotes with attribution)
#   - code      (Python code snippets with captions)

import json
import logging
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from llm.provider_factory import get_llm_client
from llm.base_client import LLMError

logger = logging.getLogger(__name__)


class BlogWriter:
    """
    Generates structured blog content matching the Figma design schema.
    
    Output is a list of section objects, NOT free-form markdown.
    Each section has: id, type, order, and type-specific content.
    """

    # Valid section types (matches your Figma design)
    SECTION_TYPES = ["heading", "paragraph", "list", "quote", "code"]

    SYSTEM_PROMPT = """You are an expert technical blog writer specializing in AI, \
software development, and technology trends.

Your job is to write structured, engaging blog content that:
- Delivers clear value to readers
- Uses concrete examples and data points from the research
- Maintains consistent voice throughout
- Is SEO-optimized without being spammy
- Follows the section-based structure precisely

CONTENT GUIDELINES:
- Write in conversational but professional English
- Use active voice
- Include specific companies, tools, statistics from the research
- Keep paragraphs concise (2-4 sentences ideal)
- Use lists for scannable content
- Use quotes for expert opinions or key insights
- Include Python code examples where relevant (this is a technical blog)

STRUCTURE RULES:
You MUST return a JSON object with a "sections" array.
Each section MUST be one of these types:
  - "heading"   → { type, level (2 or 3), content }
  - "paragraph" → { type, content }
  - "list"      → { type, list_style ("unordered"|"ordered"), items: [...] }
  - "quote"     → { type, content, attribution }
  - "code"      → { type, language: "python", code, caption }

OUTPUT FORMAT:
- Return ONLY valid JSON
- No markdown code fences around the JSON
- No explanations outside the JSON
- Start with { and end with }"""

    def __init__(self):
        self.llm = get_llm_client()
        self.min_words = config.BLOG_MIN_WORDS
        self.max_words = config.BLOG_MAX_WORDS

    def write(self, outline: dict, research: dict) -> dict:
        """
        Generate structured blog sections from outline + research.
        
        Args:
            outline: Output from OutlineGenerator.generate()
            research: Output from TopicResearcher.research()
        
        Returns:
            Dictionary with:
              - sections: list of section objects
              - excerpt: short summary (150 chars)
              - word_count: total words across all sections
        """
        topic = outline.get("title", "Unknown Topic")
        logger.info(f"[writer] Writing blog for: {topic[:60]}...")

        user_prompt = self._build_prompt(outline, research)

        try:
            result = self.llm.complete_json(
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=5000,
                temperature=0.7,   # balanced: creative but grounded
                task_name="Blog Writing",
            )
        except LLMError as e:
            logger.error(f"[writer] LLM error: {e}")
            raise

        # Validate and clean up the sections
        sections = self._validate_sections(result.get("sections", []))
        excerpt = result.get("excerpt", "").strip()

        # If excerpt not provided, generate one from first paragraph
        if not excerpt:
            excerpt = self._generate_excerpt_from_sections(sections)

        # Count words across all sections
        word_count = self._count_words(sections)

        logger.info(
            f"[writer] ✓ Generated {len(sections)} sections, {word_count} words"
        )

        return {
            "sections": sections,
            "excerpt": excerpt,
            "word_count": word_count,
        }

    def _build_prompt(self, outline: dict, research: dict) -> str:
        """Build the blog writing prompt with outline + research context."""
        
        title = outline.get("title", "")
        primary_kw = outline.get("primary_keyword", "")
        intro = outline.get("introduction", {})
        conclusion = outline.get("conclusion", {})
        sections_plan = outline.get("sections", [])

        # Format the section plan for the prompt
        sections_str = ""
        for i, sec in enumerate(sections_plan, 1):
            heading = sec.get("heading", f"Section {i}")
            purpose = sec.get("purpose", "")
            key_points = sec.get("key_points", [])
            example = sec.get("include_example", "")
            words = sec.get("estimated_words", 200)

            sections_str += f"\nSECTION {i}: {heading}\n"
            sections_str += f"  Purpose: {purpose}\n"
            sections_str += f"  Target words: ~{words}\n"
            if key_points:
                sections_str += f"  Points to cover:\n"
                for pt in key_points[:5]:
                    sections_str += f"    - {pt}\n"
            if example:
                sections_str += f"  Example to include: {example}\n"

        # Research data
        stats = research.get("key_statistics", [])[:5]
        tools = research.get("tools_and_platforms", [])[:5]
        use_cases = research.get("use_cases", [])[:3]

        stats_str = "\n".join(f"  - {s}" for s in stats)
        
        tools_str = ""
        for tool in tools:
            if isinstance(tool, dict):
                tools_str += f"  - {tool.get('name', '')}: {tool.get('purpose', '')}\n"

        use_cases_str = ""
        for uc in use_cases:
            if isinstance(uc, dict):
                use_cases_str += f"  - {uc.get('title', '')}: {uc.get('description', '')[:100]}\n"

        prompt = f"""Write a complete blog post following this outline.

BLOG TITLE: {title}
PRIMARY KEYWORD: {primary_kw}
TARGET LENGTH: {self.min_words}-{self.max_words} words

INTRODUCTION PLAN:
  Hook: {intro.get('hook', '')}
  Context: {intro.get('context', '')}
  Promise: {intro.get('promise', '')}

SECTIONS TO WRITE:
{sections_str}

CONCLUSION PLAN:
  Summary: {conclusion.get('summary', '')}
  CTA: {conclusion.get('call_to_action', '')}

RESEARCH DATA TO USE (include these specifics!):

Key Statistics:
{stats_str}

Tools & Platforms:
{tools_str}

Use Cases:
{use_cases_str}

Now generate the blog with this EXACT JSON structure:

{{
  "excerpt": "A compelling 1-2 sentence summary (150 chars max) for previews/social",
  "sections": [
    {{
      "type": "paragraph",
      "content": "Opening paragraph that hooks the reader..."
    }},
    {{
      "type": "heading",
      "level": 2,
      "content": "First Main Section Heading"
    }},
    {{
      "type": "paragraph",
      "content": "Section content..."
    }},
    {{
      "type": "list",
      "list_style": "unordered",
      "items": [
        "First bullet point",
        "Second bullet point",
        "Third bullet point"
      ]
    }},
    {{
      "type": "heading",
      "level": 2,
      "content": "Second Main Section Heading"
    }},
    {{
      "type": "paragraph",
      "content": "..."
    }},
    {{
      "type": "quote",
      "content": "A powerful quote or insight from the research",
      "attribution": "Person Name, Company/Role"
    }},
    {{
      "type": "code",
      "language": "python",
      "code": "# Practical Python example\\nfrom langchain import Agent\\nagent = Agent()",
      "caption": "Brief description of what this code does"
    }},
    {{
      "type": "heading",
      "level": 2,
      "content": "Final Section Heading"
    }},
    {{
      "type": "paragraph",
      "content": "Concluding paragraph with call-to-action..."
    }}
  ]
}}

CRITICAL REQUIREMENTS:
1. Start with 1-2 introduction paragraphs (NO heading before them)
2. Use "heading" sections to structure the content (level 2 for main sections)
3. Include AT LEAST 1 "list" section (bullet points work best)
4. Include AT LEAST 1 "quote" from an expert (real or plausible)
5. Include AT LEAST 1 "code" section with Python code (relevant to the topic)
6. End with a concluding paragraph (with call-to-action)
7. Total words across all "content" fields should be {self.min_words}-{self.max_words}
8. Reference specific tools/companies/stats from the research
9. Use ONLY these section types: heading, paragraph, list, quote, code
10. Return ONLY the JSON object

Now write the blog:"""

        return prompt

    def _validate_sections(self, raw_sections: list) -> list:
        """
        Validate and clean the sections array.
        - Remove invalid section types
        - Assign IDs and order numbers
        - Ensure required fields are present
        """
        if not isinstance(raw_sections, list):
            logger.warning("[writer] Sections is not a list — returning empty")
            return []

        validated = []
        order = 1

        for raw_section in raw_sections:
            if not isinstance(raw_section, dict):
                continue

            section_type = raw_section.get("type", "").lower().strip()
            if section_type not in self.SECTION_TYPES:
                logger.warning(f"[writer] Skipping invalid type: {section_type}")
                continue

            # Build clean section object
            clean_section = {
                "id": f"sec_{order:03d}",
                "type": section_type,
                "order": order,
            }

            # Add type-specific fields
            if section_type == "heading":
                level = raw_section.get("level", 2)
                if level not in [2, 3, 4]:
                    level = 2
                clean_section["level"] = level
                clean_section["content"] = str(raw_section.get("content", "")).strip()

            elif section_type == "paragraph":
                clean_section["content"] = str(raw_section.get("content", "")).strip()
                if not clean_section["content"]:
                    continue

            elif section_type == "list":
                style = raw_section.get("list_style", "unordered")
                if style not in ["unordered", "ordered"]:
                    style = "unordered"
                clean_section["list_style"] = style
                
                items = raw_section.get("items", [])
                if not isinstance(items, list):
                    continue
                # Clean items — must be strings
                clean_items = [str(item).strip() for item in items if str(item).strip()]
                if not clean_items:
                    continue
                clean_section["items"] = clean_items

            elif section_type == "quote":
                clean_section["content"] = str(raw_section.get("content", "")).strip()
                clean_section["attribution"] = str(
                    raw_section.get("attribution", "")
                ).strip()
                if not clean_section["content"]:
                    continue

            elif section_type == "code":
                clean_section["language"] = "python"  # forced per requirements
                clean_section["code"] = str(raw_section.get("code", "")).strip()
                clean_section["caption"] = str(raw_section.get("caption", "")).strip()
                if not clean_section["code"]:
                    continue

            validated.append(clean_section)
            order += 1

        return validated

    def _count_words(self, sections: list) -> int:
        """Count total words across all text content in sections."""
        total = 0
        for section in sections:
            if section["type"] in ["heading", "paragraph", "quote"]:
                total += len(section.get("content", "").split())
            elif section["type"] == "list":
                for item in section.get("items", []):
                    total += len(str(item).split())
            elif section["type"] == "code":
                total += len(section.get("caption", "").split())
        return total

    def _generate_excerpt_from_sections(self, sections: list) -> str:
        """Generate excerpt from first paragraph if not provided."""
        for section in sections:
            if section["type"] == "paragraph":
                content = section.get("content", "")
                # Take first 150 chars, break at word boundary
                if len(content) <= 150:
                    return content
                excerpt = content[:150].rsplit(" ", 1)[0]
                return excerpt + "..."
        return "Read this blog for insights and practical tips."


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
    print("   BLOG WRITER — TEST RUN")
    print("=" * 70)

    # Load previous test outputs
    outline_file = Path("test_outline_output.json")
    research_file = Path("test_research_output.json")

    if not outline_file.exists() or not research_file.exists():
        print(f"\n❌ Missing test files. Run these first:")
        print(f"   python research/researcher.py")
        print(f"   python writer/outline_generator.py")
        sys.exit(1)

    print(f"\n📂 Loading outline from: {outline_file}")
    with open(outline_file, "r", encoding="utf-8") as f:
        outline = json.load(f)

    print(f"📂 Loading research from: {research_file}")
    with open(research_file, "r", encoding="utf-8") as f:
        research = json.load(f)

    print(f"\n📌 Blog title: {outline.get('title', 'N/A')}")
    print(f"\n📝 Writing blog (takes 30-60 seconds)...\n")

    writer = BlogWriter()

    try:
        result = writer.write(outline, research)

        print("\n" + "=" * 70)
        print("   BLOG GENERATED")
        print("=" * 70)

        print(f"\n📄 EXCERPT:\n   {result['excerpt']}")
        print(f"\n📊 STATS:")
        print(f"   Total sections: {len(result['sections'])}")
        print(f"   Total words   : {result['word_count']}")

        # Count by type
        type_counts = {}
        for sec in result['sections']:
            t = sec['type']
            type_counts[t] = type_counts.get(t, 0) + 1
        
        print(f"\n📋 SECTION BREAKDOWN:")
        for t, count in sorted(type_counts.items()):
            print(f"   {t:12} : {count}")

        print(f"\n📑 SECTIONS PREVIEW:")
        for section in result['sections']:
            sid = section['id']
            stype = section['type']
            order = section['order']

            if stype == 'heading':
                level = section.get('level', 2)
                content = section.get('content', '')[:60]
                print(f"\n   [{order}] {sid} | HEADING H{level}")
                print(f"       {content}")

            elif stype == 'paragraph':
                content = section.get('content', '')[:100]
                print(f"\n   [{order}] {sid} | PARAGRAPH")
                print(f"       {content}...")

            elif stype == 'list':
                style = section.get('list_style', 'unordered')
                items = section.get('items', [])
                print(f"\n   [{order}] {sid} | LIST ({style}, {len(items)} items)")
                for item in items[:3]:
                    print(f"       • {str(item)[:80]}")

            elif stype == 'quote':
                content = section.get('content', '')[:80]
                attrib = section.get('attribution', '')
                print(f"\n   [{order}] {sid} | QUOTE")
                print(f"       \"{content}...\"")
                print(f"       — {attrib}")

            elif stype == 'code':
                code = section.get('code', '')
                caption = section.get('caption', '')
                lines = code.split('\n')
                print(f"\n   [{order}] {sid} | CODE ({len(lines)} lines)")
                print(f"       Caption: {caption[:60]}")
                for line in lines[:3]:
                    print(f"       │ {line[:60]}")

        # Save output
        output_file = Path("test_blog_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Full blog saved to: {output_file}")

        print("\n" + "=" * 70)
        print("   ✅ Blog generation complete!")
        print("=" * 70 + "\n")

    except LLMError as e:
        print(f"\n❌ LLM Error: {e}")
        sys.exit(1)