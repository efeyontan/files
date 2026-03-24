"""
Simple Flask web UI for Redline Index.
Provides a browser interface to start crawls, inspect progress, and search.
"""

import os
import socket
import threading
import time
from dataclasses import dataclass
from typing import List, Optional

from flask import Flask, jsonify, render_template, request

try:
    from ..crawler import Crawler, ThreadSafeIndex
    from ..search import Searcher
    from ..storage import FlatFileIndexStore
except ImportError:
    from crawler import Crawler, ThreadSafeIndex
    from search import Searcher
    from storage import FlatFileIndexStore


@dataclass
class CrawlSession:
    session_id: int
    seed_url: str
    started_at: float
    config: dict
    index: ThreadSafeIndex
    searcher: Searcher
    status: str = "running"
    ended_at: Optional[float] = None


class WebUI:
    def __init__(self, crawler: Crawler, index: ThreadSafeIndex, searcher: Searcher, port: int = 5050):
        self.crawler = crawler
        self.index = index
        self.searcher = searcher
        self.storage = FlatFileIndexStore(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "storage", "p.data"))
        self.port = self._resolve_port(port)
        self._state_lock = threading.RLock()
        self._crawl_thread = None
        self._current_seed_url = ""
        self._default_config = {
            "depth": crawler.max_depth,
            "workers": crawler.max_workers,
            "queue": crawler.queue_limit,
            "rps": round(1.0 / crawler._delay, 2),
        }
        self._sessions: List[CrawlSession] = []
        self._next_session_id = 1
        self._current_session_id: Optional[int] = None

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        template_dir = os.path.join(base_dir, "templates")
        static_dir = os.path.join(base_dir, "static")
        self.app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
        self._setup_routes()

    @staticmethod
    def _resolve_port(requested_port: int) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", requested_port))
                return requested_port
            except OSError:
                sock.bind(("127.0.0.1", 0))
                return int(sock.getsockname()[1])

    def _setup_routes(self):
        @self.app.route("/")
        def index():
            return render_template("index.html")

        @self.app.route("/api/stats")
        def stats():
            with self._state_lock:
                self._sync_session_state_locked()
                crawler_stats = self.crawler.stats
                index_stats = self.index.stats()
                defaults = dict(self._default_config)
                seed_url = self._current_seed_url
                current_session = self._find_session_locked(self._current_session_id)
                aggregate_pages = sum(session.index.stats()["total_pages"] for session in self._sessions)
                aggregate_tokens = sum(session.index.stats()["total_tokens"] for session in self._sessions)

            return jsonify({
                "crawled": crawler_stats.crawled,
                "queued": crawler_stats.queued,
                "errors": crawler_stats.errors,
                "back_pressure_events": crawler_stats.back_pressure_events,
                "active_fetches": crawler_stats.active_fetches,
                "elapsed": crawler_stats.elapsed(),
                "running": crawler_stats.running,
                "pages": index_stats["total_pages"],
                "tokens": index_stats["total_tokens"],
                "aggregate_pages": aggregate_pages,
                "aggregate_tokens": aggregate_tokens,
                "seed_url": seed_url,
                "defaults": defaults,
                "session_id": current_session.session_id if current_session else None,
                "session_status": current_session.status if current_session else "idle",
                "session_count": len(self._sessions),
            })

        @self.app.route("/api/start", methods=["POST"])
        def start_crawl():
            payload = request.get_json(silent=True) or {}
            seed_url = str(payload.get("url", "")).strip()
            if not seed_url:
                return jsonify({"error": "URL is required"}), 400

            if not seed_url.startswith(("http://", "https://")):
                seed_url = f"https://{seed_url}"

            try:
                depth = max(0, int(payload.get("depth", self._default_config["depth"])))
                workers = max(1, int(payload.get("workers", self._default_config["workers"])))
                queue_limit = max(1, int(payload.get("queue", self._default_config["queue"])))
                rps = max(0.1, float(payload.get("rps", self._default_config["rps"])))
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid crawl settings"}), 400

            with self._state_lock:
                self._sync_session_state_locked()
                if self.crawler.stats.running:
                    return jsonify({"error": "A crawl is already running"}), 409

                self.index = ThreadSafeIndex()
                self.searcher = Searcher(self.index)
                self.storage.reset()
                self.crawler = Crawler(
                    index=self.index,
                    max_depth=depth,
                    max_workers=workers,
                    queue_limit=queue_limit,
                    rate_limit_rps=rps,
                    on_page_crawled=self._persist_page,
                )
                self._default_config = {
                    "depth": depth,
                    "workers": workers,
                    "queue": queue_limit,
                    "rps": rps,
                }
                self._current_seed_url = seed_url

                session = CrawlSession(
                    session_id=self._next_session_id,
                    seed_url=seed_url,
                    started_at=time.time(),
                    config=dict(self._default_config),
                    index=self.index,
                    searcher=self.searcher,
                )
                self._next_session_id += 1
                self._current_session_id = session.session_id
                self._sessions.append(session)
                self._crawl_thread = self.crawler.start_background(seed_url)

            return jsonify({
                "ok": True,
                "seed_url": seed_url,
                "config": self._default_config,
                "session_id": self._current_session_id,
            })

        @self.app.route("/api/stop", methods=["POST"])
        def stop_crawl():
            with self._state_lock:
                self._sync_session_state_locked()
                if not self.crawler.stats.running:
                    return jsonify({"error": "No active crawl to stop"}), 409

                self.crawler.stop()
                session = self._find_session_locked(self._current_session_id)
                if session:
                    session.status = "stopped"
                    session.ended_at = time.time()

            return jsonify({"ok": True, "message": "Crawl stopped"})

        @self.app.route("/api/search", methods=["GET"])
        def search():
            query = request.args.get("q", "").strip()
            if not query:
                return jsonify({"results": []})

            with self._state_lock:
                self._sync_session_state_locked()
                combined = []
                for session in sorted(self._sessions, key=lambda item: item.session_id, reverse=True):
                    for result in session.searcher.search_full(query, top_k=20):
                        combined.append({
                            "url": result.url,
                            "source_url": result.source_url,
                            "depth": result.depth,
                            "score": result.score,
                            "snippet": result.snippet,
                            "seed_url": session.seed_url,
                            "session_id": session.session_id,
                            "session_status": session.status,
                        })
                combined.sort(key=lambda item: (-item["score"], -item["session_id"], item["depth"]))
                results = combined[:30]

            return jsonify({
                "query": query,
                "results": results,
                "count": len(results),
            })

        @self.app.route("/search", methods=["GET"])
        def quiz_search():
            query = request.args.get("query", "").strip()
            sort_by = request.args.get("sortBy", "relevance").strip().lower()
            hits = self.storage.search(query)
            if sort_by != "relevance":
                hits.sort(key=lambda item: item.url)

            return jsonify({
                "query": query,
                "sortBy": sort_by,
                "results": [
                    {
                        "word": hit.word,
                        "url": hit.url,
                        "origin": hit.origin,
                        "depth": hit.depth,
                        "frequency": hit.frequency,
                        "relevance_score": hit.relevance_score,
                    }
                    for hit in hits
                ],
                "count": len(hits),
            })

        @self.app.route("/api/pages")
        def pages():
            with self._state_lock:
                self._sync_session_state_locked()
                pages_list = []
                for session in sorted(self._sessions, key=lambda item: item.session_id, reverse=True):
                    for record in session.index.pages_snapshot(limit=50):
                        pages_list.append({
                            "url": record.url,
                            "title": record.title,
                            "depth": record.depth,
                            "source_url": record.source_url,
                            "seed_url": session.seed_url,
                            "session_id": session.session_id,
                            "session_status": session.status,
                        })
                pages_list = pages_list[:150]

            return jsonify({"pages": pages_list, "total": len(pages_list)})

        @self.app.route("/api/sessions")
        def sessions():
            with self._state_lock:
                self._sync_session_state_locked()
                payload = [
                    {
                        "session_id": session.session_id,
                        "seed_url": session.seed_url,
                        "status": session.status,
                        "started_at": session.started_at,
                        "ended_at": session.ended_at,
                        "pages": session.index.stats()["total_pages"],
                        "tokens": session.index.stats()["total_tokens"],
                    }
                    for session in sorted(self._sessions, key=lambda item: item.session_id, reverse=True)
                ]
            return jsonify({"sessions": payload, "total": len(payload)})

    def _find_session_locked(self, session_id: Optional[int]) -> Optional[CrawlSession]:
        if session_id is None:
            return None
        for session in self._sessions:
            if session.session_id == session_id:
                return session
        return None

    def _sync_session_state_locked(self) -> None:
        session = self._find_session_locked(self._current_session_id)
        if session and session.status == "running" and not self.crawler.stats.running:
            session.status = "complete"
            session.ended_at = time.time()

    def _persist_page(self, record) -> None:
        tokens = ThreadSafeIndex.tokenize_with_frequency(f"{record.title} {record.text}")
        self.storage.append_page(record, tokens)

    def run(self):
        print(f"\nWeb UI running at http://localhost:{self.port}")
        self.app.run(host="0.0.0.0", port=self.port, debug=False, use_reloader=False)

    def run_background(self):
        thread = threading.Thread(target=self.run, daemon=True)
        thread.start()
        return thread
