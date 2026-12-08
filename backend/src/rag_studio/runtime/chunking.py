"""청킹(rag_runtime — Studio·내보내기 공통, 순수 함수).

입력: 파서 블록(정규화 텍스트 기준 char 범위)과 ChunkConfig. 출력: 청크(정규화 텍스트 범위 + 내용 해시).
청크 내용은 항상 text[char_start:char_end] 이므로 원문 역추적이 구조적으로 보장된다.

크기 기준은 STEP 03에서 글자 수다. 임베딩 모델 토크나이저 기준(max_tokens)은 STEP 04에서 추가한다.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

Method = Literal["paragraph", "fixed", "structure"]
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|\n")  # '다.'·'요.'도 마침표로 끝나 함께 잡힌다


@dataclass(frozen=True)
class ChunkConfig:
    method: Method = "paragraph"
    max_chars: int = 800
    overlap_chars: int = 50
    respect_pages: bool = True  # 쪽 경계에서 청크를 끊는다(PDF)

    def __post_init__(self) -> None:
        if self.method not in ("paragraph", "fixed", "structure"):
            raise ValueError("지원하지 않는 청킹 방식이에요")
        if self.max_chars < 50:
            raise ValueError("max_chars는 50 이상이어야 해요")
        if not 0 <= self.overlap_chars <= self.max_chars // 2:
            raise ValueError("overlap_chars는 0 이상, max_chars의 절반 이하여야 해요")

    def canonical(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    def hash(self) -> str:
        return hashlib.sha256(("chunking.v1:" + self.canonical()).encode()).hexdigest()


@dataclass(frozen=True)
class BlockSpan:
    char_start: int
    char_end: int
    page: int | None = None
    kind: str = "text"


@dataclass(frozen=True)
class ChunkSpan:
    seq: int
    char_start: int
    char_end: int
    page: int | None
    text: str
    content_hash: str


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def _split_long(text: str, start: int, end: int, cfg: ChunkConfig) -> list[tuple[int, int]]:
    """긴 구간을 문장 경계 우선으로 max_chars 이하 조각으로 나눈다(overlap 적용)."""
    out: list[tuple[int, int]] = []
    pos = start
    while pos < end:
        hard = min(pos + cfg.max_chars, end)
        cut = hard
        if hard < end:
            window = text[pos:hard]
            best = -1
            for m in SENTENCE_END.finditer(window):
                if m.end() >= cfg.max_chars // 2:
                    best = m.start()
            if best > 0:
                cut = pos + best
        # 앞뒤 공백 제거
        s, e = pos, cut
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e > s:
            out.append((s, e))
        if cut >= end:
            break
        nxt = max(cut - cfg.overlap_chars, pos + 1)
        pos = nxt
    return out


def chunk(text: str, blocks: Sequence[BlockSpan], cfg: ChunkConfig) -> list[ChunkSpan]:
    spans: list[tuple[int, int, int | None]] = []
    if cfg.method == "fixed":
        groups = [(0, len(text), None)] if not cfg.respect_pages else _page_groups(blocks)
        for s, e, p in groups:
            spans += [(a, b, p) for a, b in _split_long(text, s, e, cfg)]
    elif cfg.method == "structure":
        spans = _structure_spans(text, blocks, cfg)
    else:
        cur: list[BlockSpan] = []

        def flush() -> None:
            if not cur:
                return
            s, e, p = cur[0].char_start, cur[-1].char_end, cur[0].page
            if e - s <= cfg.max_chars:
                spans.append((s, e, p))
            else:
                spans.extend((a, b, p) for a, b in _split_long(text, s, e, cfg))
            cur.clear()

        for b in blocks:
            if cur:
                same_page = not cfg.respect_pages or b.page == cur[0].page
                if not same_page or b.char_end - cur[0].char_start > cfg.max_chars:
                    flush()
            cur.append(b)
        flush()
    out = []
    for i, (s, e, p) in enumerate(spans):
        t = text[s:e]
        out.append(ChunkSpan(seq=i, char_start=s, char_end=e, page=p, text=t, content_hash=_hash(t)))
    return out


def _page_groups(blocks: Sequence[BlockSpan]) -> list[tuple[int, int, int | None]]:
    groups: list[tuple[int, int, int | None]] = []
    for b in blocks:
        if groups and groups[-1][2] == b.page:
            s, _, p = groups[-1]
            groups[-1] = (s, b.char_end, p)
        else:
            groups.append((b.char_start, b.char_end, b.page))
    return groups


def _structure_spans(text: str, blocks: Sequence[BlockSpan], cfg: ChunkConfig) -> list[tuple[int, int, int | None]]:
    """Keep section boundaries and structured records distinct without rewriting source offsets."""
    spans: list[tuple[int, int, int | None]] = []
    group: list[BlockSpan] = []
    atomic = {"table_row", "record"}

    def flush() -> None:
        if not group:
            return
        start, end, page = group[0].char_start, group[-1].char_end, group[0].page
        if end - start <= cfg.max_chars:
            spans.append((start, end, page))
        else:
            spans.extend((a, b, page) for a, b in _split_long(text, start, end, cfg))
        group.clear()

    for block in blocks:
        if group:
            same_page = not cfg.respect_pages or block.page == group[0].page
            new_section = block.kind == "heading"
            if (
                not same_page
                or new_section
                or block.kind in atomic
                or block.char_end - group[0].char_start > cfg.max_chars
            ):
                flush()
        group.append(block)
        if block.kind in atomic:
            flush()
    flush()
    return spans
