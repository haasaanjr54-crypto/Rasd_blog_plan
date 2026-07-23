# Blog Planner Agent

An autonomous AI-powered blog generation pipeline that scrapes trending tech topics from the web, researches them, writes full bilingual (English + Arabic) blog posts, generates SEO metadata, fetches images, and saves everything as structured JSON — ready for backend integration.

## Features

- **Multi-Source Scraping** — Collects trending topics from Reddit, Hacker News, Dev.to, GitHub, Google News, Medium, and Product Hunt
- **Smart Deduplication** — Fuzzy title matching merges cross-source duplicates and boosts scores
- **Multi-Factor Ranking** — Weighted scoring across popularity, recency, relevance, and cross-source validation
- **Multi-Provider LLM** — OpenRouter + Nara Router support with configurable model chains across both providers
- **LLM-Powered Pipeline** — 5 LLM calls per blog (research, outline, write, SEO, translate) with automatic model fallback
- **Bilingual Output** — Full English + Arabic translation with code preservation
- **SEO Optimization** — Meta titles, descriptions, focus keywords, and URL slugs
- **Image Fetching** — Unsplash API integration with caching and rate limiting
- **Structured Storage** — File-based database with master index, individual blog files, and export for backend import

## Architecture

```
Topic (scraped)
    ↓
1. Research        (LLM call)
    ↓
2. Outline         (LLM call)
    ↓
3. Write Blog      (LLM call)
    ↓
4. SEO Metadata    (LLM call)
    ↓
5. Translate AR    (LLM call)
    ↓
6. Fetch Image     (Unsplash API)
    ↓
7. Assemble + Save (JSON)
    ↓
✅ Bilingual Blog JSON
```

## Project Structure

```
Rasd_blog_plan/
├── main.py                  # Entry point
├── config.py                # Central configuration
├── orchestrator.py          # Pipeline orchestration
├── install.py               # Smart installer
├── requirements.txt         # Python dependencies
├── .env.example             # Environment template
├── llm/
│   ├── base_client.py       # Shared LLM base class (retry, fallback, errors)
│   ├── openrouter_client.py # OpenRouter provider
│   ├── nara_router_client.py# Nara Router provider
│   └── provider_factory.py  # Factory + cross-provider chain client
├── scrapers/
│   ├── base_scraper.py      # Base class + Topic model
│   ├── reddit_scraper.py
│   ├── hackernews_scraper.py
│   ├── devto_scraper.py
│   ├── github_scraper.py
│   ├── google_news_scraper.py
│   └── medium_scraper.py
├── ranker/
│   ├── deduplicator.py      # Fuzzy topic deduplication
│   └── trend_ranker.py      # Multi-factor scoring
├── research/
│   └── researcher.py        # LLM-powered topic research
├── writer/
│   ├── outline_generator.py # Blog outline generation
│   ├── blog_writer.py       # Structured section-based writing
│   └── translator.py        # English → Arabic translation
├── seo/
│   └── seo_packager.py      # SEO metadata generation
├── images/
│   └── unsplash_fetcher.py  # Unsplash image fetching + caching
├── storage/
│   ├── blog_database.py     # File-based blog storage
│   └── topic_queue.py       # Topic queue management
├── utils/
│   ├── file_utils.py
│   └── text_utils.py
└── templates/
    └── blog_template.html   # HTML rendering template
```

## Quick Start

### 1. Install

```bash
python install.py
```

This will:
- Verify Python 3.10+
- Install all dependencies from `requirements.txt`
- Create project folders
- Set up `.env` from template

### 2. Configure API Keys

Edit `.env` and add your keys:

```env
LLM_PROVIDER=openrouter

OPENROUTER_API_KEY=sk-or-v1-your-key-here
NARA_API_KEY=sk-nry-your-key-here
UNSPLASH_ACCESS_KEY=your-unsplash-access-key
```

Get your keys:
- **OpenRouter**: https://openrouter.ai/keys (free tier available)
- **Nara Router**: https://router.bynara.id/docs (free tier available)
- **Unsplash**: https://unsplash.com/oauth/applications

### 3. Test LLM Connection

```bash
python llm/openrouter_client.py
```

### 4. Generate Blogs

```bash
# Generate 1 blog (default)
python pipeline/single_blog.py

# Generate 5 blogs with 30s delay between each
python pipeline/single_blog.py --count 5 --wait 30
```

## Configuration

All settings are in `config.py` and can be overridden via `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `openrouter` | `openrouter`, `nara`, or `chain` |
| `OPENROUTER_API_KEY` | — | Required for OpenRouter/chain mode |
| `NARA_API_KEY` | — | Required for Nara/chain mode |
| `MODEL_CHAIN` | — | Custom chain (only when `LLM_PROVIDER=chain`) |
| `PRIMARY_MODEL` | `meta-llama/llama-4-maverick:free` | Primary LLM model |
| `FALLBACK_MODEL_1` | `deepseek/deepseek-chat-v3-0324:free` | First fallback |
| `FALLBACK_MODEL_2` | `google/gemini-2.0-flash-exp:free` | Second fallback |
| `FALLBACK_MODEL_3` | `qwen/qwen3-235b-a22b:free` | Third fallback |
| `NARA_MODEL_1` | `nemotron-3-ultra` | Nara primary model |
| `NARA_MODEL_2` | `laguna-s-2.1` | Nara fallback 1 |
| `NARA_MODEL_3` | `glm-5.2-free` | Nara fallback 2 |
| `BLOG_MIN_WORDS` | `800` | Minimum blog word count |
| `BLOG_MAX_WORDS` | `1200` | Maximum blog word count |
| `MAX_TOPICS_PER_SOURCE` | `10` | Max topics per scraper |
| `SCRAPER_TIMEOUT` | `15` | HTTP timeout (seconds) |
| `OUTPUT_DIR` | `output` | Output directory path |
| `LOG_LEVEL` | `INFO` | Logging level |

## Multi-Provider LLM Support

The agent supports three provider modes:

### `openrouter` (default)
Uses OpenRouter models only. Backward-compatible — no config changes needed.

```env
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=sk-or-v1-...
```

### `nara`
Uses Nara Router models only. Great free tier with large context windows.

```env
LLM_PROVIDER=nara
NARA_API_KEY=sk-nry-...
```

**Free Nara Models:** `nemotron-3-ultra` (1M ctx), `laguna-s-2.1` (262K ctx), `glm-5.2-free` (1M ctx), `agnes-2.0-flash` (512K, vision), `mistral-large` (252K)

### `chain`
Mixed model chain across both providers. Each pipeline step uses a specific model from either provider.

```env
LLM_PROVIDER=chain
OPENROUTER_API_KEY=sk-or-v1-...
NARA_API_KEY=sk-nry-...
MODEL_CHAIN=nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free, nara/laguna-s-2.1
```

**Chain format:** `"provider/model, provider/model, ..."` — models cycle through the chain across the 5 LLM calls per blog.

## Scrapers

| Source | Method | Notes |
|--------|--------|-------|
| Reddit | RSS feed | Configurable subreddits |
| Hacker News | Algolia API | Top stories + comments |
| Dev.to | REST API | Tag-based filtering |
| GitHub | Trending page | Multi-language support |
| Google News | RSS feed | Configurable queries |
| Medium | RSS feed | Tag-based |

## LLM Fallback Chain

All providers (`OpenRouterClient`, `NaraRouterClient`) share the same base class and automatically fall back to the next model on:

- **Rate limits** (HTTP 429/503)
- **Empty responses**
- **Truncated responses** (hit max_tokens)
- **Invalid JSON** (when JSON is required)
- **Server errors** (HTTP 5xx)

**OpenRouter:** Models tried in order: Primary → Fallback 1 → Fallback 2 → Fallback 3

**Nara Router:** Models tried in order: Nara Model 1 → Nara Model 2 → Nara Model 3

**Chain mode:** Each pipeline step uses a specific model; if it fails, the chain tries the next model in the chain.

## Output Format

Each blog is saved as a JSON file matching this schema:

```json
{
  "id": "001",
  "status": "draft",
  "title": { "en": "...", "ar": "..." },
  "excerpt": { "en": "...", "ar": "..." },
  "slug": "blog-post-slug",
  "category": { "en": "AI", "ar": "الذكاء الاصطناعي", "slug": "ai" },
  "tags": [{ "en": "Tag", "ar": "وسم" }],
  "thumbnail": { "url": "...", "credit": {...} },
  "sections": [
    {
      "id": "sec_001",
      "type": "heading|paragraph|list|quote|code",
      "order": 1,
      "content": { "en": "...", "ar": "..." }
    }
  ],
  "seo": {
    "seo_title": { "en": "...", "ar": "..." },
    "meta_description": { "en": "...", "ar": "..." },
    "focus_keyword": { "en": "...", "ar": "..." }
  },
  "stats": { "word_count_en": 1000, "reading_time_minutes": 4 },
  "generation_stats": { "llm_calls": 5, "generation_time_seconds": 120 }
}
```

## Storage Layout

```
output/
├── blogs_index.json          # Master list (all metadata)
├── database_export.json      # Full export for backend import
├── blogs/
│   ├── 001_ai-agents-guide.json
│   ├── 002_rag-tutorial.json
│   └── ...
└── markdown/
    ├── 001_ai-agents-guide.md
    └── ...
```

## Testing Individual Components

Each module can be tested independently:

```bash
# Test scrapers
python scrapers/hackernews_scraper.py

# Test deduplication + ranking
python ranker/trend_ranker.py

# Test research
python research/researcher.py

# Test outline generation
python writer/outline_generator.py

# Test blog writing
python writer/blog_writer.py

# Test translation
python writer/translator.py

# Test SEO
python seo/seo_packager.py

# Test image fetching
python images/unsplash_fetcher.py

# Test database
python storage/blog_database.py

# Test full pipeline
python pipeline/single_blog.py --count 1
```

## Requirements

- Python 3.10+
- At least one LLM API key: OpenRouter and/or Nara Router (both have free tiers)
- Unsplash API key (optional, for images)

## License

MIT
