"""sentence-transformers(PyTorch CPU) 스모크: multilingual-e5-small로 한국어 문장 임베딩.

결과 벡터를 work/st_vectors.json에 저장해 ONNX 후보와 비교한다.
"""

import json
import sys
import time
from pathlib import Path

from sentence_transformers import SentenceTransformer

from _texts import PASSAGES, QUERY

MODEL = "intfloat/multilingual-e5-small"
work = Path(sys.argv[1])
t0 = time.perf_counter()
model = SentenceTransformer(MODEL, device="cpu")
load_s = time.perf_counter() - t0
texts = [f"query: {QUERY}"] + [f"passage: {p}" for p in PASSAGES]
t1 = time.perf_counter()
emb = model.encode(texts, normalize_embeddings=True)
enc_ms = (time.perf_counter() - t1) * 1000
scores = (emb[1:] @ emb[0]).tolist()
best = max(range(len(scores)), key=scores.__getitem__)
(work / "st_vectors.json").write_text(json.dumps(emb.tolist()))
ok = emb.shape == (len(texts), 384) and best == 0
print(json.dumps({"ok": ok, "model": MODEL, "dim": int(emb.shape[1]), "load_s": round(load_s, 1),
                  "encode_ms_for_texts": round(enc_ms, 1), "n_texts": len(texts),
                  "scores": [round(s, 4) for s in scores], "best": best}))
sys.exit(0 if ok else 1)
