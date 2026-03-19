#!/usr/bin/env python3
"""
redline_index — main entry point.

Usage:
  python main.py --url https://example.com --depth 2 --workers 6
  python main.py --url https://en.wikipedia.org/wiki/Web_crawler --depth 3 --workers 8 --rps 3
  python main.py --search-only "web crawler"   # search previously built index (future)
"""

import argparse
import sys
import threading
import time

from crawler import ThreadSafeIndex, Crawler
from search import Searcher


def parse_args():
    p = argparse.ArgumentParser(
        description="Redline Index — concurrent web crawler + search engine"
    )
    p.add_argument("--url",       default="https://en.wikipedia.org/wiki/Web_crawler",
                   help="Seed URL to start crawling")
    p.add_argument("--depth",     type=int, default=2,
                   help="Maximum crawl depth (default: 2)")
    p.add_argument("--workers",   type=int, default=6,
                   help="Number of parallel fetcher threads (default: 6)")
    p.add_argument("--queue",     type=int, default=10000,
                   help="Max queue depth for back-pressure (default: 10000)")
    p.add_argument("--rps",       type=float, default=5.0,
                   help="Max requests per second across all workers (default: 5)")
    p.add_argument("--no-ui",     action="store_true",
                   help="Disable live dashboard (plain log output)")
    p.add_argument("--web",       action="store_true",
                   help="Use web UI instead of CLI dashboard (requires Flask)")
    p.add_argument("--port",      type=int, default=5050,
                   help="Port for web UI (default: 5050)")
    p.add_argument("--query",     default=None,
                   help="Run a one-shot search after crawling (non-interactive)")
    return p.parse_args()


def interactive_search(searcher: Searcher, crawler: Crawler):
    """Simple REPL for searching while crawler runs in background."""
    print("\n[Search] Type a query and press Enter. Ctrl+C to quit.\n")
    while True:
        try:
            query = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting search REPL.")
            break
        if not query:
            continue
        results = searcher.search_full(query, top_k=10)
        if not results:
            print("  No results yet — index may still be building.\n")
        for i, r in enumerate(results, 1):
            print(f"  {i}. {r.url}")
            print(f"     ↳ via {r.source_url or 'seed'}  depth={r.depth}  score={r.score:.0f}")
            if r.snippet:
                print(f"     '{r.snippet}'")
            print()


def main():
    args = parse_args()

    index   = ThreadSafeIndex()
    crawler = Crawler(
        index=index,
        max_depth=args.depth,
        max_workers=args.workers,
        queue_limit=args.queue,
        rate_limit_rps=args.rps,
    )
    searcher = Searcher(index)

    if args.web:
        try:
            from ui.webui import WebUI
            web_ui = WebUI(crawler, index, searcher, port=args.port)
            web_ui.run_background()
            if web_ui.port != args.port:
                print(f"\nℹ️  Port {args.port} kullanımdaydı, boş port seçildi: {web_ui.port}")
            print(f"\n🌐 Web UI started at http://localhost:{web_ui.port}")
            print("Use the browser form to choose a URL and start crawling.")
            print("Press Ctrl+C to stop.\n")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\nShutting down...")
            return
        except ImportError:
            print("Flask not installed. Install it with: pip install flask")
            print("Falling back to CLI dashboard...\n")
            args.web = False

    print(f"\n🕷  Starting crawl: {args.url}")
    print(f"   depth={args.depth}  workers={args.workers}  "
          f"queue_limit={args.queue}  rps={args.rps}\n")

    crawl_thread = crawler.start_background(args.url)

    if args.no_ui or args.query:
        # ── Non-interactive mode ──────────────────────────────────────
        try:
            while crawl_thread.is_alive():
                s = crawler.stats
                idx = index.stats()
                print(
                    f"\r  crawled={s.crawled:5,}  queued={s.queued:4,}  "
                    f"errors={s.errors:3,}  bp={s.back_pressure_events:3,}  "
                    f"pages={idx['total_pages']:5,}  tokens={idx['total_tokens']:6,}",
                    end="", flush=True,
                )
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        print()

        if args.query:
            print(f"\nSearch: '{args.query}'")
            results = searcher.search_full(args.query)
            if not results:
                print("  No results found.")
            for i, r in enumerate(results, 1):
                print(f"  {i}. {r.url}  (depth={r.depth}, score={r.score:.0f})")
                print(f"     via: {r.source_url or 'seed'}")
        return

    # ── Try rich dashboard, fall back to plain ────────────────────────
    try:
        from ui import RichDashboard, RICH
        if RICH:
            dash = RichDashboard(crawler, index, searcher)
            dash.run()
        else:
            raise ImportError
    except ImportError:
        from ui import PlainDashboard
        dash = PlainDashboard(crawler, index, searcher)
        dash_thread = threading.Thread(target=dash.run, daemon=True)
        dash_thread.start()
        interactive_search(searcher, crawler)
        dash.stop()

    # Wait for crawl to finish cleanly
    crawl_thread.join(timeout=5)
    final = index.stats()
    print(f"\n✅ Done. Pages indexed: {final['total_pages']:,}  "
          f"Unique tokens: {final['total_tokens']:,}")


if __name__ == "__main__":
    main()
