# writer/outline_generator.py
# Uses LLM to generate a detailed blog outline from research data
# 
# The outline serves as the "blueprint" for the blog writer:
#   - Title (SEO-friendly)
#   - Introduction hook + context
#   - 4-6 main sections with subpoints
#   - Practical examples section
#   - Conclusion with call-to-action

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from llm.provider_factory import get_llm_client
from llm.base_client import LLMError

logger = logging.getLogger(__name__)


class OutlineGenerator:
    """
    Generate structured blog outlines from research data.
    
    Takes research data (from TopicResearcher) and produces a detailed
    outline that the blog writer will follow.
    """

    SYSTEM_PROMPT = """You are an expert content strategist and technical blog writer.

Your job is to create detailed, engaging blog outlines that:
- Hook readers in the introduction
- Deliver clear value throughout
- Are structured for SEO (proper headings, keyword-rich)
- Match reader intent and skill level
- Have a strong call-to-action conclusion

OUTLINE GUIDELINES:
- Titles should be compelling AND SEO-friendly (60 chars or less)
- Each section should have a clear purpose
- Include specific examples and data points from the research
- Use active voice and clear language
- Structure for scannability (readers skim first, read later)

OUTPUT FORMAT:
You MUST respond with a valid JSON object matching the requested schema.
No markdown code fences, no explanations outside the JSON.
Start with { and end with }."""

    def __init__(self):
        self.llm = get_llm_client()
        self.min_words = config.BLOG_MIN_WORDS
        self.max_words = config.BLOG_MAX_WORDS
        self.style = config.BLOG_STYLE

    def generate(self, research_data: dict) -> dict:
        """
        Generate a blog outline from research data.
        
        Args:
            research_data: Output from TopicResearcher.research()
        
        Returns:
            Dictionary with outline structure
        """
        topic = research_data.get("topic", "Unknown Topic")
        logger.info(f"[outline] Generating outline for: {topic[:60]}...")

        user_prompt = self._build_prompt(research_data)

        try:
            outline = self.llm.complete_json(
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=3500,
                temperature=0.6,
                task_name="Outline Generation",
            )
        except LLMError as e:
            logger.error(f"[outline] LLM error: {e}")
            raise

        outline = self._validate_and_fill(outline, topic)

        logger.info(f"[outline] ✓ Outline generated with {len(outline.get('sections', []))} sections")
        return outline

    def _build_prompt(self, research: dict) -> str:
        """Build the outline generation prompt from research data."""

        topic = research.get("topic", "")
        overview = research.get("overview", "")
        target_audience = research.get("target_audience", "tech readers")

        latest_dev_str = "\n".join(
            f"  - {d}" for d in research.get("latest_developments", [])[:5]
        )
        stats_str = "\n".join(
            f"  - {s}" for s in research.get("key_statistics", [])[:5]
        )

        use_cases_str = ""
        for uc in research.get("use_cases", [])[:4]:
            if isinstance(uc, dict):
                use_cases_str += f"  - {uc.get('title', 'N/A')}: {uc.get('description', '')[:120]}\n"

        tools_str = ""
        for tool in research.get("tools_and_platforms", [])[:5]:
            if isinstance(tool, dict):
                tools_str += f"  - {tool.get('name', 'N/A')}: {tool.get('purpose', '')[:80]}\n"

        takeaways_str = "\n".join(
            f"  - {t}" for t in research.get("key_takeaways", [])[:5]
        )

        prompt = f"""Create a detailed blog outline based on this research.

TOPIC: {topic}

TARGET AUDIENCE: {target_audience}

BLOG SPECS:
- Word count: {self.min_words}-{self.max_words} words
- Tone: {self.style.get('tone', 'conversational and informative')}
- Style: {self.style.get('style', 'educational with practical examples')}
- SEO-optimized: Yes

RESEARCH SUMMARY:
{overview[:600]}

RECENT DEVELOPMENTS:
{latest_dev_str}

KEY STATISTICS:
{stats_str}

USE CASES:
{use_cases_str}

TOOLS/PLATFORMS:
{tools_str}

KEY TAKEAWAYS:
{takeaways_str}

Generate a detailed outline with this EXACT JSON structure:

{{
    "title": "The main blog title (compelling, 50-60 chars, includes primary keyword)",
    "subtitle": "Optional subtitle or tagline (up to 120 chars)",
    "meta_description_hint": "Brief note on the blog's angle for SEO (150 chars)",
    "primary_keyword": "The main SEO keyword this blog targets",
    "secondary_keywords": ["keyword1", "keyword2", "keyword3"],
    "introduction": {{
        "hook": "The opening line/paragraph that grabs attention",
        "context": "Why this topic matters right now (2-3 sentences)",
        "promise": "What the reader will learn/gain by reading this blog"
    }},
    "sections": [
        {{
            "heading": "Section 1 heading (H2, keyword-optimized)",
            "purpose": "What this section accomplishes",
            "key_points": [
                "Point 1 to cover in this section",
                "Point 2 to cover",
                "Point 3 to cover"
            ],
            "include_example": "A specific example, tool, or case to mention",
            "estimated_words": 150
        }},
        {{
            "heading": "Section 2 heading",
            "purpose": "...",
            "key_points": ["...", "...", "..."],
            "include_example": "...",
            "estimated_words": 200
        }},
        {{
            "heading": "Section 3 heading",
            "purpose": "...",
            "key_points": ["...", "...", "..."],
            "include_example": "...",
            "estimated_words": 200
        }},
        {{
            "heading": "Section 4 heading",
            "purpose": "...",
            "key_points": ["...", "...", "..."],
            "include_example": "...",
            "estimated_words": 200
        }},
        {{
            "heading": "Section 5 heading (often 'Best Practices' or 'Tips')",
            "purpose": "...",
            "key_points": ["...", "...", "..."],
            "include_example": "...",
            "estimated_words": 150
        }}
    ],
    "conclusion": {{
        "summary": "Brief recap of the main takeaways (2-3 sentences)",
        "call_to_action": "What the reader should do next"
    }},
    "suggested_stats_to_use": [
        "Statistic 1 that would strengthen the blog",
        "Statistic 2",
        "Statistic 3"
    ],
    "suggested_examples": [
        "Real-world example or company to mention",
        "Another example",
        "Another example"
    ]
}}

REQUIREMENTS:
- Create 4-6 sections (not 3, not 7+)
- Total estimated_words should sum to approximately {self.min_words}-{self.max_words}
- The title MUST include the primary keyword naturally
- Each section heading should be SEO-friendly (use keywords)
- Focus on practical value, not fluff

Return ONLY the JSON object."""

        return prompt

    def _validate_and_fill(self, outline: dict, topic: str) -> dict:
        """Ensure outline has all required fields."""
        defaults = {
            "title": topic[:60],
            "subtitle": "",
            "meta_description_hint": "",
            "primary_keyword": topic.split()[0] if topic else "technology",
            "secondary_keywords": [],
            "introduction": {
                "hook": "",
                "context": "",
                "promise": "",
            },
            "sections": [],
            "conclusion": {
                "summary": "",
                "call_to_action": "",
            },
            "suggested_stats_to_use": [],
            "suggested_examples": [],
        }

        for key, default in defaults.items():
            if key not in outline:
                logger.warning(f"[outline] Missing '{key}' — using default")
                outline[key] = default

        if not isinstance(outline.get("sections"), list):
            outline["sections"] = []

        for i, section in enumerate(outline["sections"]):
            if not isinstance(section, dict):
                continue
            section.setdefault("heading", f"Section {i+1}")
            section.setdefault("purpose", "")
            section.setdefault("key_points", [])
            section.setdefault("include_example", "")
            section.setdefault("estimated_words", 200)

        return outline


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
    print("   OUTLINE GENERATOR — TEST RUN")
    print("=" * 70)

    research_file = Path("test_research_output.json")

    if research_file.exists():
        print(f"\n📂 Loading research from: {research_file}")
        with open(research_file, "r", encoding="utf-8") as f:
            research_data = json.load(f)
    else:
        print(f"\n⚠️  No {research_file} found — using mock research data")
        research_data = {
            "topic": "AI Agents in Business Analysis",
            "overview": "AI agents are software programs that use LLMs to autonomously perform business analysis tasks.",
            "target_audience": "business analysts and product managers",
            "latest_developments": [
                "OpenAI released GPT-4 with function calling for agent workflows",
                "Anthropic's Claude 3.5 supports tool use for data analysis",
                "Microsoft integrated Copilot agents into Power BI",
            ],
            "key_statistics": [
                "70% of enterprises are exploring AI agents in 2025",
                "AI agent market projected to reach $50B by 2027",
                "Average productivity gain: 40% in analytics tasks",
            ],
            "use_cases": [
                {"title": "Report Automation", "description": "Agents auto-generate weekly reports", "example": "PwC uses agents for audit prep"},
                {"title": "Data Cleaning", "description": "Agents identify and fix data quality issues", "example": "Uber automates ETL"},
                {"title": "Trend Detection", "description": "Agents spot patterns humans miss", "example": "Netflix content recommendations"},
            ],
            "tools_and_platforms": [
                {"name": "LangChain", "purpose": "Framework for building agents", "url": "https://langchain.com"},
                {"name": "AutoGen", "purpose": "Multi-agent orchestration by Microsoft", "url": "https://microsoft.github.io/autogen"},
                {"name": "CrewAI", "purpose": "Role-based agent teams", "url": "https://crewai.com"},
            ],
            "key_takeaways": [
                "AI agents excel at repetitive analytical tasks",
                "Human oversight is still essential",
                "Start with narrow use cases, expand gradually",
            ],
        }

    print(f"\n📌 Topic: {research_data.get('topic', 'Unknown')}")
    print(f"\n📝 Generating outline (takes 15-30 seconds)...\n")

    generator = OutlineGenerator()

    try:
        outline = generator.generate(research_data)

        print("\n" + "=" * 70)
        print("   OUTLINE GENERATED")
        print("=" * 70)

        print(f"\n📰 TITLE: {outline['title']}")
        if outline.get('subtitle'):
            print(f"    Subtitle: {outline['subtitle']}")

        print(f"\n🔑 Primary Keyword: {outline['primary_keyword']}")

        print(f"\n📚 SECTIONS ({len(outline.get('sections', []))}):")
        total_words = 0
        for i, section in enumerate(outline.get('sections', []), 1):
            words = section.get('estimated_words', 0)
            total_words += words
            print(f"\n   {i}. {section.get('heading', 'Untitled')}")
            print(f"      Est. words   : {words}")

        print(f"\n   TOTAL ESTIMATED WORDS: {total_words}")

        output_file = Path("test_outline_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(outline, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Full outline saved to: {output_file}")

        print("\n" + "=" * 70)
        print("   ✅ Outline generated successfully!")
        print("=" * 70 + "\n")

    except LLMError as e:
        print(f"\n❌ LLM Error: {e}")
        sys.exit(1)