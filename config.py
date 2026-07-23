import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)

BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / os.getenv("OUTPUT_DIR", "output")
TEMPLATES_DIR = BASE_DIR / "templates"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_CHAT_ENDPOINT = f"{OPENROUTER_BASE_URL}/chat/completions"

SITE_URL = "https://github.com/blog-planner-agent"
SITE_NAME = "Blog Planner Agent"

PRIMARY_MODEL = os.getenv("PRIMARY_MODEL", "meta-llama/llama-4-maverick:free")

FALLBACK_MODELS = [
    os.getenv("FALLBACK_MODEL_1", "deepseek/deepseek-chat-v3-0324:free"),
    os.getenv("FALLBACK_MODEL_2", "google/gemini-2.0-flash-exp:free"),
    os.getenv("FALLBACK_MODEL_3", "qwen/qwen3-235b-a22b:free"),
]

ALL_MODELS = [PRIMARY_MODEL] + FALLBACK_MODELS

LLM_MAX_TOKENS = 4096
LLM_TEMPERATURE = 0.7
LLM_MAX_RETRIES = 3
LLM_RETRY_DELAYS = [2, 4, 8]
LLM_REQUEST_TIMEOUT = 120

SCRAPER_TIMEOUT = int(os.getenv("SCRAPER_TIMEOUT", "15"))
MAX_TOPICS_PER_SOURCE = int(os.getenv("MAX_TOPICS_PER_SOURCE", "10"))
MIN_SOURCES_REQUIRED = int(os.getenv("MIN_SOURCES_REQUIRED", "2"))

SCRAPER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

RELEVANCE_KEYWORDS = [
    "ai", "artificial intelligence", "machine learning", "ml",
    "deep learning", "neural network", "llm", "large language model",
    "gpt", "chatgpt", "claude", "gemini", "llama", "mistral",
    "generative ai", "gen ai", "prompt", "rag", "agent", "automation",
    "software", "programming", "developer", "code", "coding",
    "python", "javascript", "typescript", "rust", "go", "java",
    "api", "framework", "library", "open source", "github",
    "technology", "tech", "startup", "saas", "cloud", "aws",
    "data", "analytics", "database", "devops", "kubernetes",
    "blockchain", "web3", "cybersecurity", "security",
    "productivity", "tool", "platform", "workflow", "model",
    "benchmark", "performance", "fine-tuning", "training",
]

SCRAPER_SOURCES = {
    "reddit": {
    "enabled": True,
    "subreddits": [
        "artificial", "OpenAI",   # Just 2 for testing
    ],
        "base_url": "https://www.reddit.com",
        "sort": "hot",
        "time_filter": "day",
    },
    "hackernews": {
        "enabled": True,
        "base_url": "https://hacker-news.firebaseio.com/v0",
        "api_url": "https://hn.algolia.com/api/v1",
        "num_stories": 30,
    },
    "devto": {
        "enabled": True,
        "base_url": "https://dev.to/api",
        "tags": ["ai", "machinelearning", "programming", "technology"],
        "top_days": 7,
    },
    "github": {
        "enabled": True,
        "base_url": "https://github.com/trending",
        "languages": ["python", "javascript", ""],
        "since": "weekly",
    },
    "google_news": {
        "enabled": True,
        "base_url": "https://news.google.com/rss/search",
        "queries": [
            "artificial intelligence technology",
            "machine learning software",
            "AI tools 2025",
        ],
    },
    "medium": {
        "enabled": True,
        "base_url": "https://medium.com/feed/tag",
        "tags": ["artificial-intelligence", "machine-learning", "technology"],
    },
    "producthunt": {
        "enabled": True,
        "base_url": "https://www.producthunt.com",
        "topics": ["artificial-intelligence", "developer-tools"],
    },
}

RANKING_WEIGHTS = {
    "popularity": 0.30,
    "recency": 0.25,
    "relevance": 0.25,
    "cross_source": 0.20,
}

DEDUP_SIMILARITY_THRESHOLD = 0.75
TOP_N_TOPICS = 10

BLOG_MIN_WORDS = int(os.getenv("BLOG_MIN_WORDS", "800"))
BLOG_MAX_WORDS = int(os.getenv("BLOG_MAX_WORDS", "1200"))
BLOG_OUTPUT_FORMAT = os.getenv("BLOG_OUTPUT_FORMAT", "both")

BLOG_STYLE = {
    "tone": "conversational and informative",
    "audience": "beginner to intermediate tech readers",
    "style": "educational with practical examples",
    "include_statistics": True,
    "include_use_cases": True,
    "include_tools": True,
    "seo_optimized": True,
}

OUTPUT_FILES = {
    "blog_markdown": "blog_post.md",
    "blog_html": "blog_post.html",
    "seo_metadata": "seo_metadata.json",
    "research_data": "research_data.json",
    "trending_topics": "trending_topics.json",
    "outline": "outline.json",
}

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def validate_config():
    errors = []
    if not OPENROUTER_API_KEY:
        errors.append("OPENROUTER_API_KEY is not set.")
    if OPENROUTER_API_KEY and not OPENROUTER_API_KEY.startswith("sk-"):
        errors.append("OPENROUTER_API_KEY looks invalid. It should start with 'sk-'")
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        errors.append(f"Cannot write to output directory: {OUTPUT_DIR}")
    return len(errors) == 0, errors


def get_config_summary():
    masked_key = "Not set"
    if OPENROUTER_API_KEY:
        if len(OPENROUTER_API_KEY) > 12:
            masked_key = f"{OPENROUTER_API_KEY[:8]}...{OPENROUTER_API_KEY[-4:]}"
        else:
            masked_key = "***set***"
    enabled_sources = [
        name for name, cfg in SCRAPER_SOURCES.items()
        if cfg.get("enabled", True)
    ]
    return {
        "api_key": masked_key,
        "primary_model": PRIMARY_MODEL,
        "fallback_models": FALLBACK_MODELS,
        "enabled_sources": enabled_sources,
        "top_n_topics": TOP_N_TOPICS,
        "blog_words": f"{BLOG_MIN_WORDS}-{BLOG_MAX_WORDS}",
        "output_format": BLOG_OUTPUT_FORMAT,
        "output_dir": str(OUTPUT_DIR),
    }


if __name__ == "__main__":
    is_valid, errors = validate_config()
    if is_valid:
        print("Configuration is valid!")
        print("\nConfig Summary:")
        for key, value in get_config_summary().items():
            print(f"  {key}: {value}")
    else:
        print("Configuration errors found:")
        for error in errors:
            print(f"  - {error}")