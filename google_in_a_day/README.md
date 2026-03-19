# Redline Index

Concurrent web crawler + real-time search engine — built with **pure Python stdlib** (no Scrapy, no BeautifulSoup, no external HTTP libraries).

Prepared by **Ahmet Ertugrul Efe Yontan**.

```
┌─────────────────────────────────────────────────────┐
│  Seed URL  →  BFS Queue  →  Worker Pool  →  Index   │
│                    ↑ back-pressure                   │
│              Live Search ←─────────────┘             │
└─────────────────────────────────────────────────────┘
```

---

## Features

| Requirement | Implementation |
|---|---|
| Recursive BFS crawler | `Crawler` with `queue.Queue` + depth tracking |
| No high-level libs | Only `urllib`, `html.parser`, `threading` |
| Back-pressure | Bounded `Queue(maxsize=N)` blocks producers |
| Thread-safe index | `RLock`-protected inverted index |
| Live search | `Searcher` reads index concurrently with writes |
| Results format | `(relevant_url, source_url, depth)` tuples |
| Rate limiting | Token-bucket style delay across all workers |
| Real-time UI | `rich` dashboard or plain-text fallback |

---

## Project Structure

```
google_in_a_day/
├── main.py                  # Entry point & CLI
├── crawler/
│   ├── __init__.py          # Crawler package
│   ├── crawler.py           # BFS crawler, worker pool, back-pressure
│   └── index.py             # Thread-safe inverted index
├── search/
│   ├── __init__.py          # Search package
│   └── searcher.py          # Live search wrapper
├── ui/
│   ├── __init__.py          # UI package
│   ├── dashboard.py         # Rich TUI / plain fallback
│   └── webui.py             # Web UI
├── templates/
│   └── index.html           # Web UI template
├── static/
│   ├── app.js               # Browser behavior
│   └── style.css            # Web UI styles
├── tests/
│   ├── __init__.py          # Tests package
│   └── test_index.py        # Unit tests
├── README.md                # This file
├── product_prd.md           # Product requirements
└── recommendation.md        # Production scaling guide
```

---

## Quick Start

### 1️⃣ Install dependencies (optional)

```bash
# For fancy Rich dashboard
pip install rich

# For web UI (recommended!)
pip install flask
```

### 2️⃣ Web UI (Easiest)

```bash
cd /Users/efeyontan/Desktop/files
python3 main.py --web --port 5050
```

Then open **http://localhost:5050** in your browser.

### 3️⃣ CLI with Rich Dashboard

```bash
python3 main.py --url https://en.wikipedia.org/wiki/Web_crawler --depth 2
```

### 4️⃣ One-shot search after crawl

```bash
python3 main.py \
  --url https://example.com \
  --depth 2 \
  --no-ui \
  --query "search term"
```

### 5️⃣ Full options

```bash
python3 main.py \
  --url     https://example.com   # Seed URL
  --depth   2                     # Max BFS depth (default 2)
  --workers 6                     # Parallel fetcher threads (default 6)
  --queue   10000                 # Back-pressure queue limit (default 10000)
  --rps     5.0                   # Max requests/sec (default 5)
  --web                           # Use web UI (requires Flask)
  --port    5050                  # Web UI port (default 5050)
  --no-ui                         # Disable Rich dashboard
  --query   "search term"         # One-shot query after crawl
```

### 6️⃣ Run tests

```bash
python3 tests/test_index.py
# or
python3 -m pytest tests/ -v
```

---

## How It Works

### Indexer (Crawler)

1. Seeds the BFS queue with `(seed_url, source="", depth=0)`.
2. `max_workers` threads pull jobs from the bounded `queue.Queue`.
3. Each worker: rate-limits → fetches HTML via `urllib` → parses links with `html.parser` → writes `PageRecord` to the shared index → enqueues child links if `depth < max_depth`.
4. **Back-pressure**: `Queue(maxsize=queue_limit)` causes producers to block when the queue is full, naturally throttling crawl speed.
5. **Visited set**: protected by `threading.Lock`; prevents any URL from being crawled twice.

### Searcher

- Reads the same `ThreadSafeIndex` using an `RLock` — safe to call while crawling.
- Uses a simple TF-style scoring (count of matching tokens).
- Returns `(url, source_url, depth)` tuples as required.

### Dashboard

- If `rich` is installed: live-updating TUI with queue depth bar, stats panel, and inline search results.
- Fallback: periodic `clear` + print loop with a blocking REPL for queries.

---

## Ethical Crawling

- Default rate limit: **5 req/sec** across all workers.
- Respects `Content-Type: text/html` — skips binary/media URLs.
- Sends a descriptive `User-Agent` header.
- Cap of **50 links per page** prevents explosive fan-out.
- For production use, add `robots.txt` parsing (see `recommendation.md`).

---

## Architecture Highlights

### Thread Safety
- **Visited Set**: `threading.Lock` protects against duplicate crawls.
- **Index**: `threading.RLock` + exclusive locking ensures data consistency under concurrent reads and writes.
- **No race conditions** even with 6+ parallel workers.

### Back-Pressure
- Bounded queue (`maxsize=200` by default) prevents memory exhaustion.
- When the queue is full, the main thread's `_enqueue()` call blocks.
- This creates natural flow control without explicit semaphores or condition variables.

### Rate Limiting
- Global token-bucket style limiter (via `_rate_lock` and sleep).
- Ensures ~5 requests/sec regardless of worker thread count.
- Configurable via `--rps` flag.

### Searching While Crawling
- The `Searcher.search()` method acquires the same `RLock` as the crawler's `add_page()`.
- Results are accurate snapshots reflecting all indexed pages at the moment of the query.
- No separate index replica needed — concurrent readers and writers are serialized by the lock.

---

## Limitations & Future Improvements

1. **No persistence**: Index is in-memory only. For production, integrate Elasticsearch or similar.
2. **Simple scoring**: Uses token count only. Implement BM25 or vector similarity for ranking.
3. **No duplicate detection**: URLs with different fragments/query strings are treated as distinct.
4. **HTML-only**: No JavaScript rendering or PDF parsing.
5. **Single machine**: No distributed crawling. See `recommendation.md` for horizontal scaling.

---

## Testing

Run the included test suite:

```bash
python tests/test_index.py
```

Or with pytest:

```bash
python -m pytest tests/ -v
```

Tests cover:
- Basic indexing and search
- No duplicate indexing
- Concurrent read/write safety (5 writers + 3 readers)
- Result tuple format `(url, source_url, depth)`
- Empty/no-result searches

---

## License & Attribution

Built as an educational project demonstrating core search engine concepts. Use freely for learning.

**Author**: Redline Index Engineering  
**Prepared by**: Ahmet Ertugrul Efe Yontan  
**Version**: 1.0  
**Date**: 2026-03
