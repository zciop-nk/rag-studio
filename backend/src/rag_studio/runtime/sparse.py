"""희소(sparse) 검색(rag_runtime): TF-IDF 코사인.

학습형 희소 가중치(BGE-M3 sparse)는 대형 모델이 필요해 선택 설치로 남기고(미검증), 기본은 모델 없이 동작하는
TF-IDF(sublinear tf, smooth idf, L2 정규화)다. BM25와 달리 질의·문서를 같은 벡터 공간의 코사인으로 비교한다.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from .tokenize import Tokenizer, get_tokenizer


def _vec(tf: Counter[str], idf: dict[str, float]) -> dict[str, float]:
    v = {t: (1 + math.log(n)) * idf[t] for t, n in tf.items() if t in idf}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {t: x / norm for t, x in v.items()}


@dataclass
class SparseIndex:
    tokenizer_name: str
    tokenizer_version: str
    doc_ids: list[str] = field(default_factory=list)
    idf: dict[str, float] = field(default_factory=dict)
    vectors: list[dict[str, float]] = field(default_factory=list)

    @classmethod
    def build(cls, ids: Sequence[str], texts: Sequence[str], tokenizer: Tokenizer) -> SparseIndex:
        tfs = [Counter(tokenizer(t)) for t in texts]
        n = len(texts)
        df: Counter[str] = Counter()
        for tf in tfs:
            df.update(tf.keys())
        idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
        return cls(tokenizer.name, tokenizer.version, list(ids), idf, [_vec(tf, idf) for tf in tfs])

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        q = _vec(Counter(get_tokenizer(self.tokenizer_name)(query)), self.idf)
        scores = [(i, sum(w * v.get(t, 0.0) for t, w in q.items())) for i, v in enumerate(self.vectors)]
        scores = [x for x in scores if x[1] > 0]
        scores.sort(key=lambda x: (-x[1], x[0]))
        return [(self.doc_ids[i], s) for i, s in scores[:k]]

    def to_json(self) -> str:
        return json.dumps(
            {
                "v": 1,
                "tokenizer": self.tokenizer_name,
                "tokenizer_version": self.tokenizer_version,
                "doc_ids": self.doc_ids,
                "idf": self.idf,
                "vectors": self.vectors,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, s: str) -> SparseIndex:
        d = json.loads(s)
        return cls(d["tokenizer"], d["tokenizer_version"], d["doc_ids"], d["idf"], d["vectors"])
