# Product Requirements Document
## Redline Index — Concurrent Web Crawler & Real-Time Search Engine

**Version:** 1.0  
**Status:** Implemented  
**Author:** Redline Index Engineering  
**Date:** 2026-03

---

## 1. Overview

"Redline Index" is an educational yet production-grade demonstration of how a search engine's core pipeline works — from raw web crawling through inverted index construction to interactive querying — built entirely on language primitives without high-level crawler frameworks.

---

## 2. Problem Statement

Most search engine tutorials rely on third-party libraries (Scrapy, BeautifulSoup, Elasticsearch) that hide the fundamental mechanics. This project exposes every layer: network I/O, HTML parsing, concurrency control, back-pressure, and real-time search — all implemented from scratch using only the standard library.

---

## 3. Goals

| Priority | Goal |
|---|---|
| P0 | Crawl a seed URL recursively to configurable depth |
| P0 | Build a thread-safe inverted index while crawling |
| P0 | Support concurrent live search during indexing |
| P1 | Implement back-pressure to prevent memory exhaustion |
| P1 | Rate-limit outbound requests to be a good web citizen |
| P2 | Provide a real-time CLI dashboard showing system state |
| P2 | Expose search results as `(url, source_url, depth)` tuples |

---

## 4. Non-Goals

- Production-grade `robots.txt` compliance (stub only)
- Persistent storage / disk-based index
- Distributed multi-node crawling
- Ranking beyond simple TF scoring (no PageRank)
- JavaScript rendering (HTML-only crawl)

---

## 5. System Architecture

```
┌───────────────────────────────────────────────────────────────┐
│                        main.py (CLI)                          │
├────────────────┬──────────────────────┬───────────────────────┤
│  Crawler       │  ThreadSafeIndex     │  Searcher             │
│                │                      │                       │
│  BFS Queue     │  RLock               │  Concurrent reads     │
│  Worker Pool   │  Inverted index      │  TF scoring           │
│  Rate Limiter  │  URL→PageRecord map  │  (url, src, depth)    │
│  Back-pressure │                      │                       │
└────────────────┴──────────────────────┴───────────────────────┘
         │                                        ▲
         └─── writes PageRecord ─────────────────►│
                                        live search reads
```

---

## 6. Component Specifications

### 6.1 Indexer (Crawler)

| Parameter | Default | Description |
|---|---|---|
| `max_depth` | 2 | Maximum BFS recursion depth |
| `max_workers` | 6 | Concurrent fetcher threads |
| `queue_limit` | 10000 | Back-pressure threshold |
| `rate_limit_rps` | 5.0 | Max requests per second |
| Request timeout | 8s | Per-request timeout |
| Max response size | 512 KB | Memory cap per page |
| Max links per page | 50 | Fan-out cap |

**Visited Set:** `set[str]` protected by `threading.Lock`. Guarantees each URL is crawled at most once, regardless of how many workers discover it simultaneously.

**Back-Pressure:** Python's `queue.Queue(maxsize=N)` is used as the work queue. When the queue reaches capacity, `put()` blocks the producing thread. This creates natural back-pressure that prevents unbounded memory growth during wide crawls.

**HTML Parsing:** A custom `HTMLParser` subclass extracts:
- `<title>` text for document title
- `<a href>` links (absolutized via `urllib.parse.urljoin`)
- Visible body text (excluding `<script>`, `<style>` tags)

### 6.2 Thread-Safe Index

**Structure:** Inverted index `Dict[token, List[PageRecord]]` plus a forward map `Dict[url, PageRecord]`.

**Locking:** `threading.RLock` (reentrant) wraps all reads and writes. This allows the same thread to acquire the lock multiple times (safe for recursive calls) while blocking concurrent writers.

**Tokenization:** Regex `[a-zA-Z0-9]+` → lowercase → stopword removal → unique set per document.

### 6.3 Searcher

- Reads index under the same lock as writers (readers block writers and vice versa; future optimization: RWLock).
- Returns tuples in the format: `(relevant_url, source_url, depth)`.
- Supports partial phrase search via token intersection.
- Safe to call concurrently with ongoing crawl.

### 6.4 Dashboard (UI)

**Rich Mode** (if `pip install rich`):
- Live-updating terminal dashboard with:
  - Status panel showing crawled pages, queued URLs, errors, elapsed time.
  - Queue depth bar with back-pressure indicator.
  - Live search results panel.
  - Input loop for interactive search queries.

**Plain-text Fallback** (no `rich`):
- Periodic screen clear + status print.
- REPL-style search loop.

---

## 7. API & CLI

### Command Line

```bash
python main.py [OPTIONS]
```

**Options:**
- `--url URL` (default: Wikipedia Web Crawler page): Seed URL to crawl.
- `--depth N` (default: 2): Maximum BFS depth.
- `--workers N` (default: 6): Number of parallel fetcher threads.
- `--queue N` (default: 10000): Max queue depth for back-pressure.
- `--rps N` (default: 5.0): Max requests per second.
- `--no-ui`: Disable Rich dashboard; use plain-text output.
- `--query TERM`: Run a one-shot search after crawling instead of interactive mode.

### Python API

```python
from crawler import Crawler, ThreadSafeIndex
from search import Searcher

index = ThreadSafeIndex()
crawler = Crawler(index, max_depth=2, max_workers=6, queue_limit=10000, rate_limit_rps=5.0)
searcher = Searcher(index)

# Start crawl in background
crawl_thread = crawler.start_background("https://example.com")

# Search while crawling
results = searcher.search("your query", top_k=10)  # [(url, source, depth), ...]

# Wait for crawl to finish
crawl_thread.join()
```

---

## 8. Data Structures

### PageRecord

```python
@dataclass
class PageRecord:
    url: str
    source_url: str  # Referrer
    depth: int       # Depth from seed
    title: str = ""
    text: str = ""
    links: List[str] = []
```

### SearchResult

```python
@dataclass
class SearchResult:
    url: str
    source_url: str
    depth: int
    score: float      # Token count match
    snippet: str = "" # Context snippet
```

---

## 9. Performance & Scalability

### Single-Machine Limits

- **Memory**: ~100-500 MB for 10k–100k pages (depends on text size).
- **Throughput**: 5 req/sec default; can be increased via `--rps` flag.
- **Latency**: Sub-second for search queries on < 1M tokens.

### Scaling to Production

See `recommendation.md` for guidance on:
- Externalizing the work queue to Kafka/Redis.
- Replacing the in-memory index with Elasticsearch.
- Implementing distributed crawling with Docker + Kubernetes.
- Adding PageRank post-processing via Spark.

---

## 10. Testing & Quality

- Unit tests in `tests/test_index.py` cover:
  - Basic indexing and search.
  - Duplicate prevention.
  - Thread-safe concurrent access (5 writers + 3 readers).
  - Result tuple format compliance.

- **No external test framework required** — tests are standalone Python.

- **Future**: Add integration tests with mocked HTTP servers.

---

## 11. Success Criteria

✅ **Implemented:**
1. Recursive BFS crawler with configurable depth.
2. Thread-safe inverted index.
3. Live search during crawling.
4. Back-pressure via bounded queue.
5. Rate-limited requests (5 req/sec default).
6. Real-time dashboard (Rich + fallback).
7. Result format: `(url, source_url, depth)`.

❌ **Out of scope (future work):**
1. Distributed crawling (Kafka-based).
2. Persistent index (Elasticsearch).
3. PageRank computation.
4. JavaScript rendering.
5. Production-grade robots.txt + sitemap parsing.

---

## 12. Operational Considerations

### Monitoring

- **Key metrics**: Pages crawled, queue depth, error count, back-pressure events.
- **Dashboard** provides real-time visibility into all of the above.

### Error Handling

- Network errors (timeout, 4xx, 5xx): Logged and skipped; crawler continues.
- Malformed HTML: Parser catches exceptions and continues.
- Duplicate URLs: Silently skipped via visited set.

### Resource Limits

- **Per-request timeout**: 8 seconds.
- **Max response per page**: 512 KB.
- **Max links extracted per page**: 50.
- **Stopwords**: ~25 common words filtered from index.

---

## 13. Documentation

- **README.md**: Quick start, architecture overview, ethical crawling.
- **product_prd.md** (this file): Full specification.
- **recommendation.md**: Production scaling strategy (2 paragraphs).
- **Inline code comments**: Explain choice of RLock, token bucket, BFS queue, etc.

---

## 14. Author & Date

**Author**: Redline Index Engineering  
**Version**: 1.0  
**Date**: 2026-03  
**Status**: Complete & tested
