"""
Flat-file persistence for quiz-friendly search indexing.

Each line in the storage file follows:
word url origin depth frequency
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List
import threading

try:
    from ..crawler.index import PageRecord
except ImportError:
    from crawler.index import PageRecord


@dataclass
class SearchHit:
    word: str
    url: str
    origin: str
    depth: int
    frequency: int
    relevance_score: int


class FlatFileIndexStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def reset(self) -> None:
        with self._lock:
            self.path.write_text("", encoding="utf-8")

    def append_page(self, record: PageRecord, tokens: Iterable[str]) -> None:
        counts = Counter(token for token in tokens if token)
        if not counts:
            return

        origin = record.source_url or "seed"
        lines = [
            f"{word} {record.url} {origin} {record.depth} {frequency}\n"
            for word, frequency in sorted(counts.items())
        ]
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.writelines(lines)

    def search(self, query: str) -> List[SearchHit]:
        normalized = query.strip().lower()
        if not normalized or not self.path.exists():
            return []

        hits: List[SearchHit] = []
        with self._lock:
            for raw_line in self.path.read_text(encoding="utf-8").splitlines():
                parts = raw_line.split()
                if len(parts) < 5:
                    continue
                word = parts[0]
                if word != normalized:
                    continue
                frequency = int(parts[-1])
                depth = int(parts[-2])
                origin = parts[-3]
                url = " ".join(parts[1:-3])
                hits.append(
                    SearchHit(
                        word=word,
                        url=url,
                        origin=origin,
                        depth=depth,
                        frequency=frequency,
                        relevance_score=(frequency * 10) + 1000 - (depth * 5),
                    )
                )

        hits.sort(key=lambda item: (-item.relevance_score, item.depth, item.url))
        return hits
