"""중복·유사 문서 감지(PLAN Data Engine '중복·유사'). 정규화 텍스트 해시(완전 일치) + MinHash(유사)."""

from __future__ import annotations

import hashlib
import re
import struct

NUM_PERM = 64
SHINGLE = 5
SIMILAR_THRESHOLD = 0.8
_MASK = (1 << 61) - 1
# 결정적 seed(재현성): 실행마다 같은 순열
_PERMS = [
    (
        int.from_bytes(hashlib.sha256(f"a{i}".encode()).digest()[:8], "big") | 1,
        int.from_bytes(hashlib.sha256(f"b{i}".encode()).digest()[:8], "big"),
    )
    for i in range(NUM_PERM)
]


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def text_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def _shingles(text: str) -> set[int]:
    t = normalize(text)
    if len(t) < SHINGLE:
        return {int.from_bytes(hashlib.blake2b(t.encode(), digest_size=8).digest(), "big")} if t else set()
    return {
        struct.unpack(">Q", hashlib.blake2b(t[i : i + SHINGLE].encode(), digest_size=8).digest())[0]
        for i in range(len(t) - SHINGLE + 1)
    }


def minhash(text: str) -> list[int]:
    sh = _shingles(text)
    if not sh:
        return [0] * NUM_PERM
    return [min(((a * x + b) & _MASK) for x in sh) for a, b in _PERMS]


def estimate_jaccard(m1: list[int], m2: list[int]) -> float:
    return sum(1 for a, b in zip(m1, m2, strict=True) if a == b) / len(m1)
