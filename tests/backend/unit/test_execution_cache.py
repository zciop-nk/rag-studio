"""Deterministic execution cache limits and isolation."""

from rag_studio.runtime.execution_cache import ExecutionCache


def test_cache_identity_mutation_eviction_and_failure():
    cache = ExecutionCache(max_entries=2, max_bytes=1024)
    source = [("doc", 1.0)]
    cached = cache.compute("search", ["index-a", "query", 5], lambda: source)
    cached.append(("changed", 0.0))
    assert cache.compute("search", ["index-a", "query", 5], lambda: []) == [("doc", 1.0)]
    assert cache.compute("search", ["index-b", "query", 5], lambda: []) == []
    cache.compute("search", ["index-c", "query", 5], lambda: [])
    assert cache.stats()["evictions"] == 1
    assert cache.stats()["entries"] == 2
    cache.compute("big", [], lambda: "x" * 2048)
    assert cache.stats()["entries"] == 2
    assert cache.stats()["payload_bytes"] <= 1024


def test_cache_does_not_store_failed_operations():
    import pytest

    cache = ExecutionCache()

    def fail():
        raise ValueError("failure")

    with pytest.raises(ValueError, match="failure"):
        cache.compute("search", ["query"], fail)
    assert cache.stats()["entries"] == 0
    assert cache.compute("search", ["query"], lambda: [1]) == [1]


def test_persistent_rank_cache_integrity_and_no_answer_storage():
    first = ExecutionCache()
    assert first.compute("bm25", ["art", "query"], lambda: [("a", 1.0)]) == [("a", 1.0)]
    first.compute("extractive", ["art", "query"], lambda: {"answer": "private evidence"})
    raw = first.dump_search("code-v1")
    assert b"private evidence" not in raw and b"query" not in raw
    second = ExecutionCache()
    assert second.restore_search(raw, "code-v2") == 0
    assert second.restore_search(raw[:-1], "code-v1") == 0
    assert second.restore_search(raw, "code-v1") == 1
    assert second.compute("bm25", ["art", "query"], lambda: []) == [("a", 1.0)]
    assert second.stats()["hits"] == 1
    assert second.compute("bm25", ["changed-art", "query"], lambda: [("b", 1.0)]) == [("b", 1.0)]
