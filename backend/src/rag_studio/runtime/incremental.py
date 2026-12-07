"""정확히 같은 passage 및 모델 ID·revision·차원에서만 이전 벡터를 재사용한다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from .dense import Embedder, IndexMismatchError, VectorIndex


class PassageReuse:
    def __init__(self, model: Embedder, wanted: set[str]) -> None:
        self.model = model
        self.model_id, self.revision, self.dim = model.model_id, model.revision, model.dim
        self.wanted = wanted
        self.cached: dict[str, np.ndarray] = {}
        self.reused = 0
        self.embedded = 0

    def seed(self, previous: VectorIndex, texts: Mapping[str, str]) -> None:
        try:
            previous.check(self.model)
        except IndexMismatchError:
            return
        if previous.matrix.shape != (len(previous.ids), self.dim) or len(set(previous.ids)) != len(previous.ids):
            return
        for cid, row in zip(previous.ids, previous.matrix, strict=True):
            text = texts.get(cid)
            if text is not None and text in self.wanted and text not in self.cached and np.isfinite(row).all():
                norm = float(np.linalg.norm(row))
                if norm == 0.0 or abs(norm - 1.0) < 1e-4:
                    self.cached[text] = row.astype(np.float32, copy=True)

    def embed(self, texts: Sequence[str], kind: str = "passage") -> np.ndarray:
        if kind != "passage":
            return self.model.embed(texts, kind=kind)
        missing = list(dict.fromkeys(t for t in texts if t not in self.cached))
        self.reused += sum(t in self.cached for t in texts)
        if missing:
            matrix = self.model.embed(missing, kind="passage")
            if matrix.shape != (len(missing), self.dim) or not np.isfinite(matrix).all():
                raise IndexMismatchError("새 임베딩의 차원 또는 수치가 올바르지 않아요")
            for text, row in zip(missing, matrix, strict=True):
                self.cached[text] = row.astype(np.float32, copy=True)
            self.embedded += len(missing)
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.stack([self.cached[t] for t in texts])

    def stats(self) -> dict[str, Any]:
        return {"reused_passages": self.reused, "embedded_unique_passages": self.embedded}
