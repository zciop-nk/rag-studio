"""Measure the actual runtime ranking kernel, not model inference or whole-request speed."""

import json
import time
from statistics import median

import numpy as np

from rag_studio.runtime.dense import exact_top_k


def main():
    rng = np.random.default_rng(42)
    results = []
    for count in (5000, 50000, 200000):
        ids = [f"d{i}" for i in range(count)]
        sims = rng.integers(-10000, 10001, size=count).astype(np.float32) / 10000

        def old(ids=ids, sims=sims):
            order = sorted(range(len(ids)), key=lambda i: (-float(sims[i]), i))
            return [(ids[i], float(sims[i])) for i in order][:100]

        def new(ids=ids, sims=sims):
            return exact_top_k(ids, sims, 100)

        assert old() == new()
        samples = {"old": [], "new": []}
        for _ in range(7):
            for name, fn in (("old", old), ("new", new)):
                start = time.perf_counter()
                fn()
                samples[name].append((time.perf_counter() - start) * 1000)
        row = {"documents": count, "rank_k": 100, "old_ms": median(samples["old"]), "new_ms": median(samples["new"])}
        row["identical"] = True
        row["speedup"] = row["old_ms"] / row["new_ms"]
        results.append(row)
        print(json.dumps(row), flush=True)
    print(json.dumps({"scope": "ranking kernel only", "results": results}))


if __name__ == "__main__":
    main()
