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

# ============================================================
# NARA ROUTER (Second LLM Provider)
# Docs: https://router.bynara.id/docs
# ============================================================
NARA_API_KEY = os.getenv("NARA_API_KEY", "")
NARA_BASE_URL = "https://router.bynara.id/v1/chat/completions"
NARA_MODELS = [
    os.getenv("NARA_MODEL_1", "nemotron-3-ultra"),
    os.getenv("NARA_MODEL_2", "laguna-s-2.1"),
    os.getenv("NARA_MODEL_3", "glm-5.2-free"),
]

# ============================================================
# PROVIDER SELECTION
# "openrouter" — Use OpenRouter only (default)
# "nara"       — Use Nara Router only
# "chain"      — Mixed model chain across both providers
# ============================================================
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openrouter")
MODEL_CHAIN = os.getenv("MODEL_CHAIN", "")

# ============================================================
# ABWAB DIGITAL BACKEND (Publishing to abwabdigital.com)
# ============================================================
ABWAB_API_URL = os.getenv("ABWAB_API_URL", "https://backend.abwabdigital.com/api/v1")
ABWAB_JWT_TOKEN = os.getenv("ABWAB_JWT_TOKEN", "")

LLM_MAX_TOKENS = 4096
LLM_TEMPERATURE = 0.7
LLM_MAX_RETRIES = 3
LLM_RETRY_DELAYS = [5, 10, 20]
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

    # Validate provider config
    if LLM_PROVIDER == "openrouter":
        if not OPENROUTER_API_KEY:
            errors.append("OPENROUTER_API_KEY is not set (required when LLM_PROVIDER=openrouter).")
        elif not OPENROUTER_API_KEY.startswith("sk-"):
            errors.append("OPENROUTER_API_KEY looks invalid. It should start with 'sk-'")
    elif LLM_PROVIDER == "nara":
        if not NARA_API_KEY:
            errors.append("NARA_API_KEY is not set (required when LLM_PROVIDER=nara).")
        elif not NARA_API_KEY.startswith("sk-nry-"):
            errors.append("NARA_API_KEY looks invalid. It should start with 'sk-nry-'")
    elif LLM_PROVIDER == "chain":
        if not MODEL_CHAIN:
            errors.append("MODEL_CHAIN is not set (required when LLM_PROVIDER=chain).")
        if not OPENROUTER_API_KEY:
            errors.append("OPENROUTER_API_KEY is not set (required for chain mode).")
        if not NARA_API_KEY:
            errors.append("NARA_API_KEY is not set (required for chain mode).")
    else:
        errors.append(f"Invalid LLM_PROVIDER: '{LLM_PROVIDER}'. Use: openrouter, nara, or chain")

    # Validate publish config
    if ABWAB_JWT_TOKEN and not ABWAB_JWT_TOKEN.startswith("eyJ"):
        errors.append("ABWAB_JWT_TOKEN looks invalid. It should be a JWT (starts with 'eyJ')")

    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        errors.append(f"Cannot write to output directory: {OUTPUT_DIR}")
    return len(errors) == 0, errors


def get_config_summary():
    # Mask API keys
    masked_openrouter = "Not set"
    if OPENROUTER_API_KEY:
        if len(OPENROUTER_API_KEY) > 12:
            masked_openrouter = f"{OPENROUTER_API_KEY[:8]}...{OPENROUTER_API_KEY[-4:]}"
        else:
            masked_openrouter = "***set***"

    masked_nara = "Not set"
    if NARA_API_KEY:
        if len(NARA_API_KEY) > 12:
            masked_nara = f"{NARA_API_KEY[:8]}...{NARA_API_KEY[-4:]}"
        else:
            masked_nara = "***set***"

    enabled_sources = [
        name for name, cfg in SCRAPER_SOURCES.items()
        if cfg.get("enabled", True)
    ]

    summary = {
        "llm_provider": LLM_PROVIDER,
        "openrouter_key": masked_openrouter,
        "nara_key": masked_nara,
        "primary_model": PRIMARY_MODEL,
        "fallback_models": FALLBACK_MODELS,
        "nara_models": NARA_MODELS,
        "model_chain": MODEL_CHAIN if LLM_PROVIDER == "chain" else "N/A",
        "enabled_sources": enabled_sources,
        "top_n_topics": TOP_N_TOPICS,
        "blog_words": f"{BLOG_MIN_WORDS}-{BLOG_MAX_WORDS}",
        "output_format": BLOG_OUTPUT_FORMAT,
        "output_dir": str(OUTPUT_DIR),
        "abwab_api_url": ABWAB_API_URL,
        "abwab_token_set": bool(ABWAB_JWT_TOKEN),
    }
    return summary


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