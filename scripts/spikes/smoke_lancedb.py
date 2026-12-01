"""LanceDB 스모크: 1만 개 384차원 벡터 저장 후 최근접 검색 결과가 NumPy 정확 검색과 같은지 확인."""

import json
import sys
import time
from pathlib import Path

import lancedb
import numpy as np

work = Path(sys.argv[1]) / "lancedb"
rng = np.random.default_rng(0)
vecs = rng.standard_normal((10_000, 384)).astype("float32")
vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
q = vecs[42] + 0.01 * rng.standard_normal(384).astype("float32")

t0 = time.perf_counter()
db = lancedb.connect(str(work))
tbl = db.create_table("chunks", data=[{"id": i, "vector": v} for i, v in enumerate(vecs)], mode="overwrite")
build_ms = (time.perf_counter() - t0) * 1000
t1 = time.perf_counter()
res = tbl.search(q).metric("cosine").limit(5).to_list()
search_ms = (time.perf_counter() - t1) * 1000
lance_ids = [r["id"] for r in res]
exact = list(np.argsort(-(vecs @ (q / np.linalg.norm(q))))[:5])
ok = lance_ids[0] == 42 and lance_ids == [int(i) for i in exact]
print(json.dumps({"ok": ok, "lance_top5": lance_ids, "numpy_top5": [int(i) for i in exact],
                  "build_ms": round(build_ms, 1), "search_ms": round(search_ms, 1)}))
sys.exit(0 if ok else 1)
