"""메타데이터 필터(rag_runtime). 탈락한 후보와 이유를 함께 돌려줘 Trace에 남긴다.

표현식: {"필드": {"eq": v} | {"ne": v} | {"in": [...]} | {"gte": v, "lte": v}}  — 여러 필드는 AND.
날짜는 ISO 문자열 비교(YYYY-MM-DD).
"""

from __future__ import annotations

import operator
from collections.abc import Mapping, Sequence
from typing import Any

_OPS: dict[str, Any] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "in": lambda v, w: v in w,
    "gte": operator.ge,
    "lte": operator.le,
    "gt": operator.gt,
    "lt": operator.lt,
}
OPS = set(_OPS)


def validate(expr: Mapping[str, Any]) -> None:
    for fld, cond in expr.items():
        if not isinstance(cond, Mapping) or not cond:
            raise ValueError(f"필드 {fld!r}의 조건은 {{연산자: 값}} 형태여야 해요")
        bad = set(cond) - OPS
        if bad:
            raise ValueError(f"지원하지 않는 연산자: {sorted(bad)}")
        if "in" in cond and not isinstance(cond["in"], list):
            raise ValueError("in 연산자 값은 목록이어야 해요")


def _match(value: Any, cond: Mapping[str, Any]) -> str | None:
    """통과하면 None, 탈락하면 이유."""
    if value is None:
        return "값 없음"
    for op, want in cond.items():
        ok = _OPS[op](value, want)
        if not ok:
            return f"{op} {want!r} 불만족(값 {value!r})"
    return None


def apply(
    ids: Sequence[str], meta: Mapping[str, Mapping[str, Any]], expr: Mapping[str, Any] | None
) -> tuple[list[str], list[dict[str, Any]]]:
    if not expr:
        return list(ids), []
    validate(expr)
    kept, dropped = [], []
    for i in ids:
        m = meta.get(i, {})
        reason = next((f"{f}: {r}" for f, c in expr.items() if (r := _match(m.get(f), c))), None)
        if reason:
            dropped.append({"id": i, "reason": reason})
        else:
            kept.append(i)
    return kept, dropped
