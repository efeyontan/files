"""
Basic unit tests for the index and searcher.
Run: python -m pytest tests/ -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import threading
from crawler import ThreadSafeIndex, PageRecord
from search import Searcher


def make_record(url, source, depth, title, text):
    return PageRecord(url=url, source_url=source, depth=depth,
                      title=title, text=text)


def test_basic_index_and_search():
    idx = ThreadSafeIndex()
    idx.add_page(make_record("http://a.com", "", 0,
                              "Python Programming", "python web crawler tutorial"))
    idx.add_page(make_record("http://b.com", "http://a.com", 1,
                              "Web Crawlers", "scrapy beautiful soup urllib"))

    searcher = Searcher(idx)
    results = searcher.search("python crawler")
    assert len(results) >= 1
    urls = [r[0] for r in results]
    assert "http://a.com" in urls


def test_no_duplicate_indexing():
    idx = ThreadSafeIndex()
    rec = make_record("http://dup.com", "", 0, "Dup", "duplicate test page")
    idx.add_page(rec)
    idx.add_page(rec)  # should be ignored
    assert idx.stats()["total_pages"] == 1


def test_concurrent_writes_and_reads():
    idx = ThreadSafeIndex()
    errors = []

    def writer(i):
        try:
            for j in range(10):
                idx.add_page(make_record(
                    f"http://t{i}-{j}.com", "", 0,
                    f"Thread {i} page {j}",
                    f"concurrent thread safety test page {i} {j}"
                ))
        except Exception as e:
            errors.append(e)

    def reader():
        try:
            for _ in range(20):
                idx.search("thread safety test")
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(5)]
    threads += [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == [], f"Concurrency errors: {errors}"
    assert idx.stats()["total_pages"] == 50


def test_search_returns_tuple_format():
    idx = ThreadSafeIndex()
    idx.add_page(make_record("http://x.com", "http://root.com", 2,
                              "Search Result Page", "search engine indexer result"))
    searcher = Searcher(idx)
    results = searcher.search("search engine")
    assert len(results) == 1
    url, source, depth = results[0]
    assert url == "http://x.com"
    assert source == "http://root.com"
    assert depth == 2


def test_empty_search():
    idx = ThreadSafeIndex()
    searcher = Searcher(idx)
    assert searcher.search("nothing here") == []


if __name__ == "__main__":
    test_basic_index_and_search()
    test_no_duplicate_indexing()
    test_concurrent_writes_and_reads()
    test_search_returns_tuple_format()
    test_empty_search()
    print("All tests passed ✓")
