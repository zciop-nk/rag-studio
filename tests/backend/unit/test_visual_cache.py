import json

from rag_studio.adapters.visual_retrieval import CACHE_PATH, read_cache, valid_vectors, write_cache
from rag_studio.storage.files import LocalFileStore


def test_visual_cache_is_project_scoped_and_invalidated(tmp_path):
    store = LocalFileStore(tmp_path)
    vectors = [[1.0, 0.0], [0.0, 1.0]]
    write_cache(store, "project_a", "key", vectors)
    assert read_cache(store, "project_a", "key", 2) == vectors
    assert read_cache(store, "project_b", "key", 2) is None
    assert read_cache(store, "project_a", "changed-model", 2) is None
    assert read_cache(store, "project_a", "key", 1) is None
    payload = json.loads(store.get("project_a", CACHE_PATH))
    payload["vectors"] = [[0.0, 1.0], [1.0, 0.0]]
    store.put("project_a", CACHE_PATH, json.dumps(payload).encode())
    assert read_cache(store, "project_a", "key", 2) is None


def test_visual_cache_rejects_invalid_vectors():
    assert not valid_vectors([[float("nan"), 1.0]], 1)
    assert not valid_vectors([[True, 0.0]], 1)
    assert not valid_vectors([[0.0, 0.0]], 1)
    assert not valid_vectors([[1.0], [0.0, 1.0]], 2)
