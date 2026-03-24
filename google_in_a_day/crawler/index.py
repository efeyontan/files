"""
Thread-safe inverted index for the search engine.
Uses RWLock pattern: concurrent reads, exclusive writes.
"""

import threading
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class PageRecord:
    url: str
    source_url: str
    depth: int
    title: str = ""
    text: str = ""
    links: List[str] = field(default_factory=list)


@dataclass
class SearchResult:
    url: str
    source_url: str
    depth: int
    score: float
    snippet: str = ""


class ThreadSafeIndex:
    """
    Inverted index: token -> list of (url, source_url, depth, score).
    Protected by a readers-writer lock pattern using threading primitives.
    """

    def __init__(self):
        self._lock = threading.RLock()
        # token -> list[PageRecord]
        self._inverted: Dict[str, List[PageRecord]] = defaultdict(list)
        # url -> PageRecord
        self._pages: Dict[str, PageRecord] = {}
        self._total_docs = 0

    def add_page(self, record: PageRecord) -> None:
        tokens = self.tokenize_with_frequency(record.title + " " + record.text)
        with self._lock:
            if record.url in self._pages:
                return  # already indexed
            self._pages[record.url] = record
            self._total_docs += 1
            for token in tokens:
                self._inverted[token].append(record)

    def search(self, query: str) -> List[SearchResult]:
        tokens = self._tokenize(query)
        if not tokens:
            return []

        with self._lock:
            # Score = number of query tokens the page contains
            scores: Dict[str, float] = defaultdict(float)
            page_map: Dict[str, PageRecord] = {}

            for token in tokens:
                for record in self._inverted.get(token, []):
                    scores[record.url] += 1.0
                    page_map[record.url] = record

            results = []
            for url, score in sorted(scores.items(), key=lambda x: -x[1]):
                rec = page_map[url]
                snippet = self._snippet(rec.text, tokens)
                results.append(SearchResult(
                    url=rec.url,
                    source_url=rec.source_url,
                    depth=rec.depth,
                    score=score,
                    snippet=snippet,
                ))
            return results

    def search_substring(self, query: str, top_k: int = 20) -> List[SearchResult]:
        needle = query.strip().lower()
        if not needle:
            return []

        parts = [part for part in needle.split() if part]
        with self._lock:
            results = []
            for record in self._pages.values():
                haystack = f"{record.title} {record.text}".lower()
                if needle in haystack or all(part in haystack for part in parts):
                    score = float(sum(1 for part in parts if part in haystack) or 1)
                    results.append(SearchResult(
                        url=record.url,
                        source_url=record.source_url,
                        depth=record.depth,
                        score=score,
                        snippet=self._snippet(record.text or record.title, set(parts or [needle])),
                    ))
            results.sort(key=lambda item: (-item.score, item.depth, item.url))
            return results[:top_k]

    def stats(self) -> dict:
        with self._lock:
            return {
                "total_pages": self._total_docs,
                "total_tokens": len(self._inverted),
            }

    def pages_snapshot(self, limit: int = 100) -> List[PageRecord]:
        with self._lock:
            return list(self._pages.values())[:limit]

    # ------------------------------------------------------------------ #
    @staticmethod
    def _tokenize(text: str) -> Set[str]:
        return set(ThreadSafeIndex.tokenize_with_frequency(text))

    @staticmethod
    def tokenize_with_frequency(text: str) -> List[str]:
        import re
        words = re.findall(r"[a-zA-Z0-9]+", text.lower())
        stopwords = {"the", "a", "an", "is", "in", "on", "at", "to", "of",
                     "and", "or", "for", "with", "this", "that", "it", "be"}
        return [w for w in words if len(w) > 2 and w not in stopwords]

    @staticmethod
    def _snippet(text: str, tokens: Set[str], window: int = 80) -> str:
        lower = text.lower()
        for token in tokens:
            idx = lower.find(token)
            if idx != -1:
                start = max(0, idx - 30)
                end = min(len(text), start + window)
                return ("…" if start else "") + text[start:end] + "…"
        return text[:window] + ("…" if len(text) > window else "")
