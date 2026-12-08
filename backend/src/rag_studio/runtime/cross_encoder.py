"""Explicit local ONNX cross-encoder inference; no implicit network or provider calls."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np


class CrossEncoder:
    """English MS MARCO experiment. Fixed pair tokenization and batch size."""

    REPO = "Xenova/ms-marco-MiniLM-L-6-v2"
    REVISION = "e746e4abf0750f080e1e996a20dfcb32482661f2"
    FILE = "onnx/model_quantized.onnx"
    MODEL = "onnx.minilm_cross_q8"
    FILES = (FILE, "tokenizer.json")

    def __init__(self, model: Path, tokenizer: Path, *, batch_size: int = 8, max_length: int = 256) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if not 1 <= batch_size <= 16 or not 64 <= max_length <= 512:
            raise ValueError("invalid cross-encoder resource limits")
        self.batch_size = batch_size
        self.max_length = max_length
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
        self.inputs = {item.name for item in self.session.get_inputs()}
        if not {"input_ids", "attention_mask"} <= self.inputs or self.inputs - {
            "input_ids",
            "attention_mask",
            "token_type_ids",
        }:
            raise ValueError("unexpected cross-encoder inputs")

    def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        out: list[float] = []
        for i in range(0, len(passages), self.batch_size):
            enc = self.tokenizer.encode_batch([(question, text) for text in passages[i : i + self.batch_size]])
            feeds: dict[str, Any] = {
                "input_ids": np.asarray([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.asarray([e.attention_mask for e in enc], dtype=np.int64),
            }
            if "token_type_ids" in self.inputs:
                feeds["token_type_ids"] = np.asarray([e.type_ids for e in enc], dtype=np.int64)
            raw = np.asarray(self.session.run(None, feeds)[0])
            if raw.shape not in {(len(enc),), (len(enc), 1)} or not np.isfinite(raw).all():
                raise ValueError("invalid cross-encoder scores")
            out.extend(float(x) for x in raw.reshape(-1))
        return out


def rerank_prefix(ids: Sequence[str], scores: Sequence[float], weight: float = 1.0) -> list[str]:
    """Reorder only the scored prefix; preserve all unscored candidates and tie order."""
    import math

    if len(scores) > len(ids) or len(set(ids)) != len(ids) or not 0 <= weight <= 1:
        raise ValueError("invalid rerank inputs")
    if not all(math.isfinite(x) for x in scores):
        raise ValueError("nonfinite rerank score")
    lexical_order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    rank = {i: r for r, i in enumerate(lexical_order, 1)}
    order = sorted(
        range(len(scores)),
        key=lambda i: (-((1 - weight) / (61 + i) + weight / (60 + rank[i])), i),
    )
    return [ids[i] for i in order] + list(ids[len(scores) :])


def installed_cross(root: Path, *, verify: bool = True) -> dict[str, Any] | None:
    folder = root / CrossEncoder.MODEL
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if data["revision"] != CrossEncoder.REVISION or set(data["files"]) != set(CrossEncoder.FILES):
            return None
        for name in CrossEncoder.FILES:
            path = folder / name
            item = data["files"][name]
            if not path.is_file() or path.stat().st_size != item["size"]:
                return None
            if verify:
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                        return None
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return None


def load_cross(root: Path) -> CrossEncoder:
    if installed_cross(root) is None:
        raise ValueError("Cross-Encoder model missing or invalid")
    folder = root / CrossEncoder.MODEL
    return CrossEncoder(folder / CrossEncoder.FILE, folder / "tokenizer.json")
