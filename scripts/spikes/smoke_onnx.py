"""Vercel 임베딩 후보 ① 경량 ONNX 스모크.

PyTorch 없이 onnxruntime + tokenizers로 multilingual-e5-small(ONNX 변환본)을 실행한다.
venv 크기(별도 측정) + 모델 파일 크기가 Vercel Python 번들 500MB 안에 드는지 판단하는 근거를 만든다.
work/st_vectors.json이 있으면 PyTorch 결과와 코사인 유사도를 비교한다.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from _texts import PASSAGES, QUERY

REPO = "Xenova/multilingual-e5-small"
work = Path(sys.argv[1])

t0 = time.perf_counter()
model_path = hf_hub_download(REPO, "onnx/model_quantized.onnx")
tok_path = hf_hub_download(REPO, "tokenizer.json")
fp32_path = hf_hub_download(REPO, "onnx/model.onnx")
dl_s = time.perf_counter() - t0


def embed(path: str, texts: list[str]) -> np.ndarray:
    tok = Tokenizer.from_file(tok_path)
    tok.enable_padding()
    tok.enable_truncation(512)
    enc = tok.encode_batch(texts)
    ids = np.array([e.ids for e in enc], dtype=np.int64)
    mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
    sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    feeds = {"input_ids": ids, "attention_mask": mask}
    if "token_type_ids" in {i.name for i in sess.get_inputs()}:
        feeds["token_type_ids"] = np.zeros_like(ids)
    out = sess.run(None, feeds)[0]
    m = mask[..., None].astype(np.float32)
    pooled = (out * m).sum(1) / m.sum(1)
    return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


texts = [f"query: {QUERY}"] + [f"passage: {p}" for p in PASSAGES]
res = {"repo": REPO, "download_s": round(dl_s, 1),
       "model_quantized_mb": round(Path(model_path).stat().st_size / 2**20, 1),
       "model_fp32_mb": round(Path(fp32_path).stat().st_size / 2**20, 1)}
ok = True
for label, path in (("quantized", model_path), ("fp32", fp32_path)):
    t1 = time.perf_counter()
    emb = embed(path, texts)
    res[f"{label}_encode_ms"] = round((time.perf_counter() - t1) * 1000, 1)
    scores = (emb[1:] @ emb[0]).tolist()
    best = max(range(len(scores)), key=scores.__getitem__)
    res[f"{label}_scores"] = [round(s, 4) for s in scores]
    res[f"{label}_best"] = best
    ok = ok and best == 0 and emb.shape[1] == 384
    st = work / "st_vectors.json"
    if st.exists():
        ref = np.array(json.loads(st.read_text()))
        res[f"{label}_cos_vs_pytorch_min"] = round(float((ref * emb).sum(1).min()), 4)
print(json.dumps({"ok": ok, **res}))
sys.exit(0 if ok else 1)
