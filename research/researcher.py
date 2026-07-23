# research/researcher.py
# Uses LLM to research a topic in depth
# 
# Given a topic title + description, the researcher returns structured data:
#   - Overview (what it is, why it matters)
#   - Latest developments
#   - Key statistics
#   - Use cases (3-5)
#   - Related tools/platforms
#   - Expert opinions / quotes
#   - Future predictions
# 
# This research feeds into the outline generator and blog writer.

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from llm.provider_factory import get_llm_client
from llm.base_client import LLMError
from scrapers.base_scraper import Topic

logger = logging.getLogger(__name__)


class TopicResearcher:
    """
    LLM-powered topic researcher.
    
    Takes a Topic object and generates comprehensive research data
    that will be used to write the blog post.
    """

    # System prompt: sets the AI's role and behavior
    SYSTEM_PROMPT = """You are an expert technology researcher and analyst \
who specializes in AI, software development, and emerging technology trends.

Your job is to research topics deeply and provide structured, factual, \
insightful analysis that will be used to write high-quality blog posts.

RESEARCH GUIDELINES:
- Provide accurate, current information (2024-2025 timeframe)
- Include specific examples, statistics, and real company/product names
- Focus on practical value for readers
- Be objective but engaging
- If you don't know something specific, indicate uncertainty rather than inventing facts
- Prefer concrete data over vague statements

OUTPUT FORMAT:
You MUST respond with a valid JSON object matching the requested schema.
Do not include markdown code fences, explanations, or any text outside the JSON.
Start your response with { and end with }."""

    def __init__(self):
        self.llm = get_llm_client()

    def research(self, topic: Topic) -> dict:
        """
        Research a topic and return structured data.
        
        Args:
            topic: The Topic object to research
        
        Returns:
            Dictionary with research fields (see prompt for schema)
        
        Raises:
            LLMError: If LLM fails to generate valid research
        """
        logger.info(f"[researcher] Researching: {topic.title[:60]}...")
        
        # Build the research prompt
        user_prompt = self._build_prompt(topic)
        
        # Ask the LLM
        try:
            research_data = self.llm.complete_json(
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=2500,
                temperature=0.4,  # low temp = focused/factual
                task_name="Topic Research",
            )
        except LLMError as e:
            logger.error(f"[researcher] LLM error: {e}")
            raise
        
        # Validate the response has required fields
        research_data = self._validate_and_fill(research_data, topic)
        
        # Add the original topic metadata
        research_data["source_topic"] = {
            "title": topic.title,
            "url": topic.url,
            "source": topic.source,
            "score": topic.score,
            "trend_score": getattr(topic, "trend_score", None),
        }
        
        logger.info(f"[researcher] ✓ Research complete")
        return research_data

    def _build_prompt(self, topic: Topic) -> str:
        """Build the user prompt with the topic details and expected schema."""
        
        # Include description if available for better context
        context = f"TOPIC TITLE: {topic.title}"
        
        if topic.description:
            context += f"\n\nCONTEXT/DESCRIPTION:\n{topic.description[:500]}"
        
        if topic.url:
            context += f"\n\nSOURCE URL: {topic.url}"
        
        if topic.tags:
            tags_str = ", ".join(str(t) for t in topic.tags[:8])
            context += f"\n\nTAGS: {tags_str}"
        
        # Full prompt with schema
        prompt = f"""{context}

Please research this topic and respond with a JSON object with this EXACT structure:

{{
    "topic": "The refined topic title (clear and specific)",
    "overview": "A 2-3 paragraph overview explaining what this is and why it matters right now",
    "latest_developments": [
        "Recent development 1 with specifics",
        "Recent development 2 with specifics",
        "Recent development 3 with specifics",
        "Recent development 4 with specifics"
    ],
    "key_statistics": [
        "Specific statistic with number and source context",
        "Another statistic with concrete data",
        "Market size, adoption rate, or growth metric",
        "Performance benchmark or comparison"
    ],
    "use_cases": [
        {{
            "title": "Use case name",
            "description": "How this is used in practice (2-3 sentences)",
            "example": "A concrete example (company, product, or scenario)"
        }},
        {{
            "title": "Another use case",
            "description": "Details...",
            "example": "Concrete example..."
        }},
        {{
            "title": "Third use case",
            "description": "Details...",
            "example": "Concrete example..."
        }}
    ],
    "tools_and_platforms": [
        {{
            "name": "Tool/Platform name",
            "purpose": "What it does",
            "url": "https://example.com (if you're confident it exists)"
        }},
        {{
            "name": "Another tool",
            "purpose": "What it does",
            "url": "https://example.com"
        }},
        {{
            "name": "Third tool",
            "purpose": "What it does",
            "url": "https://example.com"
        }}
    ],
    "expert_perspectives": [
        "A key insight or perspective from industry",
        "Another important viewpoint or analysis",
        "A commonly cited opinion or trend"
    ],
    "future_predictions": [
        "Prediction 1 for the near future (6-18 months)",
        "Prediction 2 for medium term (2-3 years)",
        "Prediction 3 about broader impact"
    ],
    "target_audience": "Who would benefit most from reading a blog on this (e.g. 'developers exploring AI tools' or 'business leaders evaluating LLM adoption')",
    "key_takeaways": [
        "The most important thing readers should learn",
        "The second most important insight",
        "The third essential point"
    ]
}}

IMPORTANT:
- All arrays should have at least 3 items
- Use specific facts, company names, and real examples
- Keep each item concise but informative
- Return ONLY the JSON object, no other text"""

        return prompt

    def _validate_and_fill(self, data: dict, topic: Topic) -> dict:
        """
        Validate the research data has all required fields.
        Fill in defaults for any missing fields.
        """
        required_fields = {
            "topic": topic.title,
            "overview": "No overview generated.",
            "latest_developments": [],
            "key_statistics": [],
            "use_cases": [],
            "tools_and_platforms": [],
            "expert_perspectives": [],
            "future_predictions": [],
            "target_audience": "General tech audience",
            "key_takeaways": [],
        }
        
        for field, default in required_fields.items():
            if field not in data:
                logger.warning(f"[researcher] Missing field '{field}' — using default")
                data[field] = default
        
        # Ensure lists are actually lists (LLMs sometimes return strings)
        list_fields = [
            "latest_developments", "key_statistics", "use_cases",
            "tools_and_platforms", "expert_perspectives",
            "future_predictions", "key_takeaways"
        ]
        
        for field in list_fields:
            if not isinstance(data[field], list):
                if isinstance(data[field], str):
                    # Try to salvage by splitting on newlines
                    data[field] = [line.strip() for line in data[field].split("\n") if line.strip()]
                else:
                    data[field] = []
        
        return data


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
    print("   TOPIC RESEARCHER — TEST RUN")
    print("=" * 70)

    # Create a test topic (like what the ranker would produce)
    test_topic = Topic(
        title="How AI Agents Are Transforming Business Analysis in 2025",
        url="https://example.com/ai-agents-business",
        source="hackernews | reddit | devto",
        score=850,
        description=(
            "AI agents are becoming increasingly capable of automating "
            "business analysis tasks. Companies are using them for data "
            "processing, report generation, and decision support."
        ),
        tags=["ai", "agents", "business", "automation", "sources:3"],
    )

    print(f"\n📌 Topic: {test_topic.title}")
    print(f"🔗 URL: {test_topic.url}")
    print(f"📊 Source: {test_topic.source}")
    print(f"⭐ Score: {test_topic.score}")
    
    print(f"\n🔬 Starting research (this takes 20-40 seconds)...\n")
    
    researcher = TopicResearcher()
    
    try:
        research = researcher.research(test_topic)
        
        print("\n" + "=" * 70)
        print("   RESEARCH RESULTS")
        print("=" * 70)
        
        print(f"\n🎯 Topic: {research['topic']}")
        
        print(f"\n📝 Overview:")
        print(f"   {research['overview'][:400]}...")
        
        print(f"\n🚀 Latest Developments ({len(research['latest_developments'])}):")
        for dev in research['latest_developments'][:3]:
            print(f"   • {dev}")
        
        print(f"\n📊 Key Statistics ({len(research['key_statistics'])}):")
        for stat in research['key_statistics'][:3]:
            print(f"   • {stat}")
        
        print(f"\n💡 Use Cases ({len(research['use_cases'])}):")
        for uc in research['use_cases'][:3]:
            if isinstance(uc, dict):
                print(f"   • {uc.get('title', 'N/A')}: {uc.get('description', '')[:100]}...")
            else:
                print(f"   • {str(uc)[:100]}")
        
        print(f"\n🛠️  Tools & Platforms ({len(research['tools_and_platforms'])}):")
        for tool in research['tools_and_platforms'][:3]:
            if isinstance(tool, dict):
                print(f"   • {tool.get('name', 'N/A')}: {tool.get('purpose', '')[:80]}")
            else:
                print(f"   • {str(tool)[:100]}")
        
        print(f"\n🎓 Key Takeaways ({len(research['key_takeaways'])}):")
        for takeaway in research['key_takeaways'][:3]:
            print(f"   • {takeaway}")
        
        print(f"\n👥 Target Audience: {research['target_audience']}")
        
        # Save to file for inspection
        output_file = Path("test_research_output.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(research, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Full research saved to: {output_file}")
        
        print("\n" + "=" * 70)
        print("   ✅ Research complete!")
        print("=" * 70 + "\n")
        
    except LLMError as e:
        print(f"\n❌ LLM Error: {e}")
        print("\nCommon causes:")
        print("  • Rate limit hit — wait a few minutes")
        print("  • Model returned invalid JSON — try running again")
        sys.exit(1)