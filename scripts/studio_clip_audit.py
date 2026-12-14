"""Public ChartQA retrieval audit; gold image indices never enter the model."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import tempfile
import time
from pathlib import Path

from huggingface_hub import hf_hub_download

from rag_studio.adapters import visual_retrieval
from rag_studio.storage.files import LocalFileStore

REPO = "HuggingFaceM4/ChartQA"
REVISION = "c9de78f4824a8bef114b3c12d52202ffdaf56d32"
FILE = "data/val-00000-of-00001-0f11003c77497969.parquet"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    path = Path(hf_hub_download(REPO, FILE, repo_type="dataset", revision=REVISION, token=False))
    rows = importlib.import_module("pyarrow.parquet").read_table(path).to_pylist()
    images, questions, hashes = [], [], []
    for row in sorted(rows, key=lambda r: hashlib.sha256(r["image"]["bytes"] + r["query"].encode()).hexdigest()):
        digest = hashlib.sha256(row["image"]["bytes"]).hexdigest()
        if digest in hashes:
            continue
        images.append(row["image"]["bytes"])
        questions.append(row["query"])
        hashes.append(digest)
        if len(images) == 8:
            break
    assert len(images) == 8
    with tempfile.TemporaryDirectory() as root:
        store = LocalFileStore(Path(root))
        start = time.perf_counter()
        matrix, digest, cold_hit = visual_retrieval.scores_with_cache(images, questions, store, "audit")
        cold_ms = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        warm, warm_digest, warm_hit = visual_retrieval.scores_with_cache(images, questions, store, "audit")
        warm_ms = (time.perf_counter() - start) * 1000
        assert not cold_hit and warm_hit and digest == warm_digest
        max_error = max(abs(a - b) for x, y in zip(matrix, warm, strict=True) for a, b in zip(x, y, strict=True))
        assert max_error <= 0.00001
        assert [visual_retrieval.rank(row, 8) for row in matrix] == [visual_retrieval.rank(row, 8) for row in warm]
    ranks = [visual_retrieval.rank(scores, 8).index(i) + 1 for i, scores in enumerate(matrix)]
    report = {
        "dataset": REPO,
        "revision": REVISION,
        "model_sha256": digest,
        "n": len(ranks),
        "recall_at_1": sum(r == 1 for r in ranks) / len(ranks),
        "recall_at_3": sum(r <= 3 for r in ranks) / len(ranks),
        "mrr": sum(1 / r for r in ranks) / len(ranks),
        "ranks": ranks,
        "cache": {"cold_ms": cold_ms, "warm_ms": warm_ms, "max_score_error": max_error, "rank_parity": True},
        "image_hashes": hashes,
        "scope": "eight distinct public validation charts; image retrieval only; no answer generation",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
