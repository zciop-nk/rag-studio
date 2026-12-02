"""자동 질문 생성(규칙 기반, rag_runtime). LLM을 쓰지 않고, 만든 문항은 반드시 사람이 검수해야 평가에 들어간다.

방식: 청크 문장 중 숫자·기간·금액 같은 값이 든 사실 문장을 고르고, 그 값을 빈칸으로 바꾼 빈칸형(cloze) 질문을 만든다.
- 정답 근거 = 그 문장의 원문 범위(청크 char_start 기준 오프셋 그대로). 기대 답 = 빈칸에 들어간 값.
- 같은 seed면 같은 문항(결정적). 지시문처럼 보이는 문장(문서 내 지시)은 쓰지 않는다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from .generate import INJECTION

SENT = re.compile(r"[^.!?\n]+[.!?]?")
VALUE = re.compile(r"\d[\d,.]*\s*(?:만\s*)?(?:원|일|개월|주|회|시간|분|년|%|퍼센트|명|박|km|킬로미터|건|차|세)")
MIN_LEN, MAX_LEN = 12, 200


@dataclass(frozen=True)
class SourceChunk:
    chunk_id: str
    document_id: str
    revision_id: str
    page: int | None
    char_start: int
    text: str
    title: str  # 문서 이름


@dataclass(frozen=True)
class Draft:
    question: str
    answer: str
    document_id: str
    revision_id: str
    page: int | None
    char_start: int
    char_end: int
    chunk_id: str


def candidates(chunk: SourceChunk) -> list[Draft]:
    out: list[Draft] = []
    for m in SENT.finditer(chunk.text):
        raw = m.group(0)
        sent = raw.strip()
        if not MIN_LEN <= len(sent) <= MAX_LEN or sent.startswith("#") or INJECTION.search(sent):
            continue
        v = VALUE.search(sent)
        if v is None:
            continue
        lead = len(raw) - len(raw.lstrip())
        start = chunk.char_start + m.start() + lead
        blank = sent[: v.start()] + "___" + sent[v.end() :]
        out.append(
            Draft(
                question=f"'{chunk.title}' 기준, 빈칸에 들어갈 값은? — {blank}",
                answer=v.group(0).strip(),
                document_id=chunk.document_id,
                revision_id=chunk.revision_id,
                page=chunk.page,
                char_start=start,
                char_end=start + len(sent),
                chunk_id=chunk.chunk_id,
            )
        )
    return out


def generate(chunks: Sequence[SourceChunk], count: int, seed: int = 42) -> list[Draft]:
    """문서별로 고르게, seed 결정적으로 count개까지. 같은 문장은 한 번만."""
    by_doc: dict[str, list[Draft]] = {}
    seen: set[tuple[str, int, int]] = set()
    for c in chunks:
        for d in candidates(c):
            key = (d.revision_id, d.char_start, d.char_end)
            if key in seen:
                continue
            seen.add(key)
            by_doc.setdefault(d.document_id, []).append(d)

    def order(d: Draft) -> str:
        return hashlib.sha256(f"{seed}:{d.revision_id}:{d.char_start}".encode()).hexdigest()

    queues = [sorted(v, key=order) for _, v in sorted(by_doc.items())]
    out: list[Draft] = []
    while len(out) < count and any(queues):
        for q in queues:
            if q and len(out) < count:
                out.append(q.pop(0))
    return out
