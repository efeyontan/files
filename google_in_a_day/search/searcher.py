"""
Searcher — thin wrapper around ThreadSafeIndex.
Supports live search while the crawler is still running.
Returns List[Tuple[relevant_url, source_url, depth]]
as specified in the requirements.
"""

from typing import List, Tuple

try:
    from ..crawler.index import SearchResult, ThreadSafeIndex
except ImportError:
    from crawler.index import SearchResult, ThreadSafeIndex


class Searcher:
    def __init__(self, index: ThreadSafeIndex):
        self._index = index

    def search(self, query: str, top_k: int = 10) -> List[Tuple[str, str, int]]:
        """
        Returns up to top_k results as (relevant_url, source_url, depth) tuples.
        Safe to call concurrently with ongoing indexing.
        """
        results: List[SearchResult] = self._index.search(query)
        return [
            (r.url, r.source_url, r.depth)
            for r in results[:top_k]
        ]

    def search_full(self, query: str, top_k: int = 10) -> List[SearchResult]:
        """Returns full SearchResult objects (with snippet and score)."""
        exact = self._index.search(query)[:top_k]
        if exact:
            return exact
        return self._index.search_substring(query, top_k=top_k)
