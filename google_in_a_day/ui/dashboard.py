"""
Real-time CLI dashboard.
Uses only Python stdlib (no curses complexity) + optional `rich` if installed.
Falls back to plain-text refresh if rich is missing.
"""

import os
import threading
import time

try:
    from ..crawler import Crawler, ThreadSafeIndex
    from ..search import Searcher
except ImportError:
    from crawler import Crawler, ThreadSafeIndex
    from search import Searcher

# ── Try to import Rich; fall back gracefully ──────────────────────────────────
try:
    from rich.console import Console  # type: ignore
    from rich.table import Table  # type: ignore
    from rich.live import Live  # type: ignore
    from rich.panel import Panel  # type: ignore
    from rich.columns import Columns  # type: ignore
    from rich.text import Text  # type: ignore
    from rich.layout import Layout  # type: ignore
    from rich import box  # type: ignore
    RICH = True
except ImportError:
    RICH = False


# ─────────────────────────────────────────────────────────────────────────────
# Plain-text fallback dashboard
# ─────────────────────────────────────────────────────────────────────────────

class PlainDashboard:
    def __init__(self, crawler: Crawler, index: ThreadSafeIndex, searcher: Searcher):
        self.crawler = crawler
        self.index = index
        self.searcher = searcher
        self._stop = threading.Event()

    def run(self):
        print("\n=== Redline Index — Live Dashboard ===")
        print("Press Ctrl+C to stop.\n")
        try:
            while not self._stop.is_set():
                stats = self.crawler.stats
                idx = self.index.stats()
                self._clear()
                print(f"Elapsed : {stats.elapsed():.1f}s")
                print(f"Crawled : {stats.crawled:,}")
                print(f"Queued  : {stats.queued:,}")
                print(f"Errors  : {stats.errors:,}")
                print(f"BP evts : {stats.back_pressure_events:,}")
                print(f"Pages   : {idx['total_pages']:,}")
                print(f"Tokens  : {idx['total_tokens']:,}")
                print(f"Status  : {'RUNNING' if stats.running else 'DONE'}")
                print("\nType a query and press Enter (or Ctrl+C to quit):")
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    def stop(self):
        self._stop.set()

    @staticmethod
    def _clear():
        os.system("cls" if os.name == "nt" else "clear")


# ─────────────────────────────────────────────────────────────────────────────
# Rich dashboard
# ─────────────────────────────────────────────────────────────────────────────

class RichDashboard:
    REFRESH_HZ = 4

    def __init__(self, crawler: Crawler, index: ThreadSafeIndex, searcher: Searcher):
        self.crawler = crawler
        self.index = index
        self.searcher = searcher
        self._console = Console()
        self._last_query: str = ""
        self._query_results: list = []
        self._query_lock = threading.Lock()
        self._stop = threading.Event()

    # ------------------------------------------------------------------ #
    def run(self):
        input_thread = threading.Thread(target=self._input_loop, daemon=True)
        input_thread.start()

        with Live(
            self._build_layout(),
            console=self._console,
            refresh_per_second=self.REFRESH_HZ,
            screen=True,
        ) as live:
            try:
                while not self._stop.is_set():
                    live.update(self._build_layout())
                    time.sleep(1 / self.REFRESH_HZ)
            except KeyboardInterrupt:
                pass

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------------ #
    def _input_loop(self):
        """Runs in background thread; reads queries from stdin."""
        while not self._stop.is_set():
            try:
                query = input()
                if query.strip():
                    results = self.searcher.search_full(query.strip(), top_k=8)
                    with self._query_lock:
                        self._last_query = query.strip()
                        self._query_results = results
            except EOFError:
                break

    # ------------------------------------------------------------------ #
    def _build_layout(self):
        stats = self.crawler.stats
        idx = self.index.stats()

        # ── Status panel ──────────────────────────────────────────────
        status_color = "green" if stats.running else "dim"
        status_text = "● INDEXING" if stats.running else "■ COMPLETE"

        stat_table = Table.grid(padding=(0, 2))
        stat_table.add_column(style="dim")
        stat_table.add_column(style="bold cyan")
        stat_table.add_row("Elapsed",  f"{stats.elapsed():.1f}s")
        stat_table.add_row("Crawled",  f"{stats.crawled:,}")
        stat_table.add_row("Queued",   f"{stats.queued:,}")
        stat_table.add_row("Errors",   f"{stats.errors:,}")
        stat_table.add_row("BP Events", f"{stats.back_pressure_events:,}")

        idx_table = Table.grid(padding=(0, 2))
        idx_table.add_column(style="dim")
        idx_table.add_column(style="bold magenta")
        idx_table.add_row("Pages",  f"{idx['total_pages']:,}")
        idx_table.add_row("Tokens", f"{idx['total_tokens']:,}")

        header = Text(f"  {status_text}  ", style=f"bold {status_color} on black")

        status_panel = Panel(
            Columns([stat_table, idx_table]),
            title=header,
            border_style=status_color,
            box=box.ROUNDED,
        )

        # ── Queue depth bar ───────────────────────────────────────────
        limit = self.crawler.queue_limit
        filled = min(stats.queued, limit)
        bar_width = 40
        fill = int(bar_width * filled / max(limit, 1))
        bar_color = "red" if filled > limit * 0.8 else "yellow" if filled > limit * 0.5 else "green"
        bar = f"[{bar_color}]{'█' * fill}{'░' * (bar_width - fill)}[/{bar_color}]"
        queue_panel = Panel(
            f"Queue depth: {stats.queued}/{limit}\n{bar}",
            title="Back-Pressure Monitor",
            border_style="blue",
            box=box.ROUNDED,
        )

        # ── Search results ────────────────────────────────────────────
        with self._query_lock:
            query = self._last_query
            results = list(self._query_results)

        if results:
            res_table = Table(box=box.SIMPLE, show_header=True, header_style="bold yellow")
            res_table.add_column("#", width=3)
            res_table.add_column("URL", overflow="fold")
            res_table.add_column("Src", overflow="fold", max_width=30)
            res_table.add_column("D", width=3)
            res_table.add_column("Score", width=6)
            for i, r in enumerate(results, 1):
                res_table.add_row(
                    str(i),
                    r.url[:60],
                    r.source_url[:30] or "seed",
                    str(r.depth),
                    f"{r.score:.0f}",
                )
            search_content = res_table
        else:
            search_content = Text(
                "Type a query below and press Enter…" if not query else f"No results for '{query}'",
                style="dim"
            )

        search_panel = Panel(
            search_content,
            title=f"Search Results{' — ' + query if query else ''}",
            border_style="magenta",
            box=box.ROUNDED,
        )

        layout = Layout()
        layout.split_column(
            Layout(status_panel, name="status", size=10),
            Layout(queue_panel,  name="queue",  size=5),
            Layout(search_panel, name="results"),
        )
        return layout
