# Replace BeautifulSoup4 with Scrapling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace BeautifulSoup4 with Scrapling for HTML parsing in the GitHub trending scraper, improving performance and gaining adaptive scraping capabilities.

**Architecture:** Only `github_scraper.py` uses BeautifulSoup. All other scrapers use RSS feeds (xml.etree) or direct API calls. We'll replace the BS4 import and parsing logic with Scrapling's `Selector` class, which provides a similar API but is ~775x faster.

**Tech Stack:** Scrapling (parser only, no fetchers needed for this task)

## Global Constraints

- Python 3.9.6 (no `X | Y` union types — use `Optional[X]`)
- Scrapling requires Python 3.10+ for full features, but the parser works on 3.9
- Keep existing test infrastructure intact
- No changes to other scrapers (they don't use BS4)

---

## File Structure

| File | Action | Purpose |
|------|--------|---------|
| `scrapers/github_scraper.py` | Modify | Replace BS4 with Scrapling Selector |
| `requirements.txt` | Modify | Replace `beautifulsoup4` + `lxml` with `scrapling` |
| `docs/superpowers/plans/2026-07-23-replace-beautifulsoup-with-scrapling.md` | Create | This plan |

---

### Task 1: Install Scrapling and Verify Parser Works

**Files:**
- Modify: `requirements.txt`

**Interfaces:**
- Consumes: None
- Produces: None (setup only)

- [ ] **Step 1: Update requirements.txt**

Replace:
```
beautifulsoup4==4.13.4
lxml==5.4.0
```

With:
```
scrapling>=0.4.0
```

- [ ] **Step 2: Install dependencies**

Run: `pip install -r requirements.txt`

Expected: Successfully installs scrapling and its parser dependencies

- [ ] **Step 3: Verify Scrapling parser works**

Run: `python3 -c "from scrapling.parser import Selector; print('OK')"`

Expected: Prints "OK"

- [ ] **Step 4: Commit**

```bash
git add requirements.txt
git commit -m "chore: replace beautifulsoup4 with scrapling"
```

---

### Task 2: Update GitHub Scraper to Use Scrapling

**Files:**
- Modify: `scrapers/github_scraper.py:17-106`

**Interfaces:**
- Consumes: Scrapling's `Selector` class
- Produces: Same `Topic` objects as before (no interface change)

- [ ] **Step 1: Replace import**

Change line 17:
```python
from bs4 import BeautifulSoup
```

To:
```python
from scrapling.parser import Selector
```

- [ ] **Step 2: Update `_scrape_language` method**

Replace the HTML parsing section (lines 86-94):

**Before (BS4):**
```python
# Parse HTML with BeautifulSoup
try:
    soup = BeautifulSoup(response.text, "lxml")
except Exception as e:
    logger.warning(f"[github] HTML parse error: {e}")
    return []

# GitHub trending repos are in <article class="Box-row">
repo_articles = soup.find_all("article", class_="Box-row")
```

**After (Scrapling):**
```python
# Parse HTML with Scrapling
try:
    page = Selector(response.text)
except Exception as e:
    logger.warning(f"[github] HTML parse error: {e}")
    return []

# GitHub trending repos are in <article class="Box-row">
repo_articles = page.css("article.Box-row")
```

- [ ] **Step 3: Update `_parse_repo` method**

Replace element selection calls. Scrapling uses CSS selectors and `.text` property:

**Line 125-131 (h2 and link):**
```python
# Before
h2 = article.find("h2")
if not h2:
    return None

link = h2.find("a")
if not link:
    return None

repo_path = link.get("href", "").strip()
```

**After:**
```python
# After
h2 = article.css("h2")
if not h2:
    return None

link = h2[0].css("a")
if not link:
    return None

repo_path = link[0].attrib.get("href", "").strip()
```

**Line 140 (repo name text):**
```python
# Before
repo_name = link.get_text(strip=True).replace(" ", "").replace("\n", "")

# After
repo_name = link[0].text.strip().replace(" ", "").replace("\n", "")
```

**Line 143-146 (description):**
```python
# Before
description_elem = article.find("p", class_="col-9")
description = ""
if description_elem:
    description = description_elem.get_text(strip=True)[:300]

# After
description_elem = article.css("p.col-9")
description = ""
if description_elem:
    description = description_elem[0].text.strip()[:300]
```

**Line 149-150 (language):**
```python
# Before
lang_elem = article.find("span", {"itemprop": "programmingLanguage"})
repo_language = lang_elem.get_text(strip=True) if lang_elem else ""

# After
lang_elem = article.css('span[itemprop="programmingLanguage"]')
repo_language = lang_elem[0].text.strip() if lang_elem else ""
```

**Line 154-160 (star count):**
```python
# Before
star_links = article.find_all("a", class_="Link--muted")
for star_link in star_links:
    href = star_link.get("href", "")
    if "stargazers" in href:
        star_text = star_link.get_text(strip=True)
        total_stars = self._parse_number(star_text)
        break

# After
star_links = article.css("a.Link--muted")
for star_link in star_links:
    href = star_link.attrib.get("href", "")
    if "stargazers" in href:
        star_text = star_link.text.strip()
        total_stars = self._parse_number(star_text)
        break
```

**Line 164-171 (period stars):**
```python
# Before
period_elem = article.find("span", class_="d-inline-block float-sm-right")
if period_elem:
    period_text = period_elem.get_text(strip=True)

# After
period_elem = article.css("span.d-inline-block.float-sm-right")
if period_elem:
    period_text = period_elem[0].text.strip()
```

- [ ] **Step 4: Update comment on line 9**

```python
# Before
# Uses BeautifulSoup for HTML parsing (already installed via requirements.txt)

# After
# Uses Scrapling for HTML parsing (adaptive, fast selector engine)
```

- [ ] **Step 5: Run scraper test**

Run: `python3 scrapers/github_scraper.py`

Expected: Successfully scrapes GitHub trending repos and prints them

- [ ] **Step 6: Commit**

```bash
git add scrapers/github_scraper.py
git commit -m "feat: replace BeautifulSoup with Scrapling in GitHub scraper"
```

---

### Task 3: Remove Unused BS4 Imports from __init__.py

**Files:**
- Modify: `scrapers/__init__.py`

**Interfaces:**
- Consumes: None
- Produces: None (cleanup)

- [ ] **Step 1: Check __init__.py for BS4 references**

Run: `grep -n "bs4\|BeautifulSoup\|lxml" scrapers/__init__.py`

Expected: No matches (BS4 is only imported in github_scraper.py)

- [ ] **Step 2: Run full scraper suite**

Run: `python3 -c "from scrapers import *; print('All scrapers import OK')"`

Expected: Prints "All scrapers import OK"

- [ ] **Step 3: Commit (if changes needed)**

```bash
git add scrapers/__init__.py
git commit -m "chore: clean up scraper imports"
```

---

### Task 4: Verify End-to-End Pipeline

**Files:**
- None (verification only)

**Interfaces:**
- Consumes: All scrapers
- Produces: Topics list

- [ ] **Step 1: Run GitHub scraper standalone**

Run: `python3 scrapers/github_scraper.py`

Expected: Scrapes 10-30 trending repos, prints them with scores

- [ ] **Step 2: Run full scraping pipeline**

Run: `python3 -c "
from scrapers.github_scraper import GitHubScraper
from scrapers.hackernews_scraper import HackerNewsScraper
from scrapers.devto_scraper import DevToScraper

gh = GitHubScraper()
hn = HackerNewsScraper()
dt = DevToScraper()

topics = gh.safe_scrape() + hn.safe_scrape() + dt.safe_scrape()
print(f'Total topics: {len(topics)}')
print(f'Sources: {set(t.source for t in topics)}')
"`

Expected: Prints total topics count and sources list

- [ ] **Step 3: Verify Scrapling is faster**

Run: `python3 -c "
import time
from scrapers.github_scraper import GitHubScraper

scraper = GitHubScraper()
start = time.time()
topics = scraper.safe_scrape()
elapsed = time.time() - start
print(f'Scraped {len(topics)} topics in {elapsed:.2f}s')
print(f'Average: {elapsed/len(topics):.3f}s per topic' if topics else 'No topics')
"`

Expected: Shows timing (should be fast, <5s total)

---

## Migration Notes

### BS4 → Scrapling API Mapping

| BeautifulSoup | Scrapling |
|---------------|-----------|
| `BeautifulSoup(html, "lxml")` | `Selector(html)` |
| `soup.find_all("article", class_="Box-row")` | `page.css("article.Box-row")` |
| `article.find("h2")` | `article.css("h2")` |
| `h2.find("a")` | `h2[0].css("a")` |
| `link.get("href", "")` | `link[0].attrib.get("href", "")` |
| `elem.get_text(strip=True)` | `elem[0].text.strip()` |
| `elem.find_all("a", class_="Link")` | `elem.css("a.Link")` |
| `elem.find("span", {"itemprop": "lang"})` | `elem.css('span[itemprop="lang"]')` |

### Key Differences

1. **Selector returns list** — Scrapling's `.css()` always returns a list, use `[0]` to get first element
2. **Attribute access** — Use `.attrib.get()` instead of `.get()`
3. **Text content** — Use `.text` property instead of `.get_text()`
4. **No lxml needed** — Scrapling uses its own fast parser
