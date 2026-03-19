"""
Recursive BFS web crawler using only Python stdlib (urllib).
Features:
  - Visited set (thread-safe) prevents double-crawling
  - Bounded queue implements back-pressure
  - Worker-pool concurrency via threading
  - Emits PageRecord objects into the shared index
"""

import queue
import threading
import time
import urllib.parse
import urllib.request
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Callable, Optional, Set

from .index import PageRecord, ThreadSafeIndex


class _LinkTitleParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: list[str] = []
        self.title: str = ""
        self.text_parts: list[str] = []
        self._in_title = False
        self._skip_tags = {"script", "style", "noscript", "head"}
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self._skip_tags:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "a":
            href = dict(attrs).get("href", "")
            if href:
                abs_url = urllib.parse.urljoin(self.base_url, href)
                parsed = urllib.parse.urlparse(abs_url)
                if parsed.scheme in ("http", "https"):
                    clean = parsed._replace(fragment="").geturl()
                    self.links.append(clean)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self._skip_tags and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip_depth:
            return
        stripped = data.strip()
        if not stripped:
            return
        if self._in_title:
            self.title = stripped
        else:
            self.text_parts.append(stripped)

    @property
    def text(self):
        return " ".join(self.text_parts)[:4000]


@dataclass
class CrawlerStats:
    crawled: int = 0
    queued: int = 0
    errors: int = 0
    back_pressure_events: int = 0
    active_fetches: int = 0
    running: bool = False
    start_time: float = field(default_factory=time.time)

    def elapsed(self) -> float:
        return time.time() - self.start_time


class Crawler:
    DEFAULT_TIMEOUT = 5
    MAX_LINKS_PER_PAGE = 200
    MAX_PAGINATION_PAGE = 400
    DEFAULT_UA = (
        "GoogleInADay/1.0 (educational crawler; "
        "github.com/example/google-in-a-day)"
    )

    def __init__(
        self,
        index: ThreadSafeIndex,
        max_depth: int = 2,
        max_workers: int = 6,
        queue_limit: int = 10000,
        rate_limit_rps: float = 5.0,
        on_page_crawled: Optional[Callable[[PageRecord], None]] = None,
    ):
        self.index = index
        self.max_depth = max_depth
        self.max_workers = max_workers
        self.queue_limit = queue_limit
        self._delay = 1.0 / max(rate_limit_rps, 0.1)
        self.on_page_crawled = on_page_crawled

        self._visited: Set[str] = set()
        self._visited_lock = threading.Lock()
        self._q: queue.Queue = queue.Queue(maxsize=queue_limit)
        self._stop_event = threading.Event()
        self._rate_lock = threading.Lock()
        self._last_request_time = 0.0
        self.stats = CrawlerStats()

    def start(self, seed_url: str) -> None:
        """Seed the crawler and block until crawl completes."""
        self._stop_event.clear()
        self._visited = set()
        self._q = queue.Queue(maxsize=self.queue_limit)
        self._last_request_time = 0.0
        self.stats = CrawlerStats(running=True)
        self._enqueue(seed_url, source_url="", depth=0)

        workers = [
            threading.Thread(target=self._worker, daemon=True)
            for _ in range(self.max_workers)
        ]
        for worker in workers:
            worker.start()

        while True:
            if self._stop_event.is_set():
                self._drain_queue()
                break
            if self._q.unfinished_tasks == 0:
                break
            time.sleep(0.1)

        self._stop_event.set()
        self.stats.running = False
        self.stats.queued = self._q.qsize()

        for worker in workers:
            worker.join(timeout=2)

    def start_background(self, seed_url: str) -> threading.Thread:
        thread = threading.Thread(target=self.start, args=(seed_url,), daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        """Signal workers to stop and drain queued work."""
        self._stop_event.set()
        self._drain_queue()
        self.stats.running = False
        self.stats.queued = self._q.qsize()

    def _enqueue(self, url: str, source_url: str, depth: int) -> bool:
        if self._stop_event.is_set():
            return False

        with self._visited_lock:
            if url in self._visited:
                return False
            self._visited.add(url)

        warned_back_pressure = False
        while not self._stop_event.is_set():
            try:
                self._q.put((url, source_url, depth), timeout=0.1)
                self.stats.queued = self._q.qsize()
                return True
            except queue.Full:
                if not warned_back_pressure:
                    self.stats.back_pressure_events += 1
                    warned_back_pressure = True
        return False

    def _enqueue_priority(self, url: str, source_url: str, depth: int) -> bool:
        """Insert urgent URLs near the front of the queue when possible."""
        if self._stop_event.is_set():
            return False

        with self._visited_lock:
            if url in self._visited:
                return False
            self._visited.add(url)

        try:
            self._q.queue.appendleft((url, source_url, depth))
            self._q.unfinished_tasks += 1
            self._q.not_empty.notify()
            self.stats.queued = self._q.qsize()
            return True
        except Exception:
            return self._enqueue(url, source_url, depth)

    def _worker(self):
        while True:
            if self._stop_event.is_set() and self._q.empty():
                return
            try:
                url, source_url, depth = self._q.get(timeout=0.2)
            except queue.Empty:
                if self._stop_event.is_set():
                    return
                continue

            try:
                self._fetch_and_index(url, source_url, depth)
            finally:
                self._q.task_done()
                self.stats.queued = self._q.qsize()

    def _rate_limit(self):
        with self._rate_lock:
            now = time.time()
            gap = self._delay - (now - self._last_request_time)
            if gap > 0:
                time.sleep(gap)
            self._last_request_time = time.time()

    def _fetch_and_index(self, url: str, source_url: str, depth: int):
        if self._stop_event.is_set():
            return
        self.stats.active_fetches += 1
        self._rate_limit()
        if self._stop_event.is_set():
            self.stats.active_fetches = max(0, self.stats.active_fetches - 1)
            return

        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": self.DEFAULT_UA,
                    "Accept": "text/html",
                },
            )
            with urllib.request.urlopen(req, timeout=self.DEFAULT_TIMEOUT) as resp:
                content_type = resp.headers.get("Content-Type", "")
                if "text/html" not in content_type:
                    return
                raw = resp.read(512_000)
                charset = resp.headers.get_content_charset() or "utf-8"
                html = raw.decode(charset, errors="replace")
        except Exception:
            self.stats.errors += 1
            self.stats.active_fetches = max(0, self.stats.active_fetches - 1)
            return

        parser = _LinkTitleParser(url)
        try:
            parser.feed(html)
        except Exception:
            pass

        record = PageRecord(
            url=url,
            source_url=source_url,
            depth=depth,
            title=parser.title or url,
            text=parser.text,
            links=parser.links,
        )
        self.index.add_page(record)
        self.stats.crawled += 1

        if self.on_page_crawled:
            self.on_page_crawled(record)

        for page_link in self._pagination_candidates(url, html):
            # Pagination is treated as the same logical layer in the site map.
            self._enqueue_priority(page_link, source_url=url, depth=depth)

        if depth < self.max_depth and not self._stop_event.is_set():
            for link in self._prioritize_links(url, parser.links)[:self.MAX_LINKS_PER_PAGE]:
                self._enqueue(link, source_url=url, depth=depth + 1)
        self.stats.active_fetches = max(0, self.stats.active_fetches - 1)

    def _drain_queue(self):
        while True:
            try:
                self._q.get_nowait()
                self._q.task_done()
            except queue.Empty:
                break
        self.stats.queued = self._q.qsize()

    @staticmethod
    def _prioritize_links(base_url: str, links: list[str]) -> list[str]:
        """Prefer same-host links and remove duplicates while preserving order."""
        base_host = urllib.parse.urlparse(base_url).netloc
        seen = set()
        same_host = []
        other_host = []

        for link in links:
            if link in seen:
                continue
            seen.add(link)
            target = same_host if urllib.parse.urlparse(link).netloc == base_host else other_host
            target.append(link)

        return same_host + other_host

    def _pagination_candidates(self, current_url: str, html: str) -> list[str]:
        """Generate likely next-page URLs for long paginated list pages."""
        if self._stop_event.is_set():
            return []

        parsed = urllib.parse.urlparse(current_url)
        path = parsed.path.rstrip("/")
        if "/danismanlar" not in path:
            return []

        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        current_page = 1
        if "pager_p" in query:
            try:
                current_page = int(query["pager_p"][0])
            except (TypeError, ValueError):
                current_page = 1

        if current_page >= self.MAX_PAGINATION_PAGE:
            return []

        if "Bulunan" not in html and "Arama Sonuclari" not in html and "Arama Sonuçları" not in html:
            return []

        next_query = dict(query)
        next_query["pager_p"] = [str(current_page + 1)]
        next_url = parsed._replace(query=urllib.parse.urlencode(next_query, doseq=True)).geturl()

        if current_page == 1 and "pager_p" not in query:
            next_url = parsed._replace(query=urllib.parse.urlencode({"pager_p": current_page + 1})).geturl()

        return [next_url]
