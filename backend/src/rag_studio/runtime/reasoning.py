"""실험적 결정적 맥락·추론 규칙. 이전 답변은 사용하지 않는다."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

FOLLOWUP = re.compile(r"^(?:그럼|그러면|그렇다면|그건|그것|그 경우|해당|이 경우|이것|그리고)\b")
RESET = re.compile(r"^(?:다른 질문|새 주제|별개로|이제 다른|주제를 바꿔|new topic\b|different question\b)", re.I)
FOLLOWUP_EN = re.compile(
    r"^(?:what about (?:it|that|this|them|those)\b|(?:and|then)\s+(?:what|how|when|where|why)\b"
    r"|(?:how long|how much|when|where|why)\s+(?:is|are|does|do|did|can|will|was|were)\s+(?:it|they)\b)",
    re.I,
)
REL_EN = re.compile(
    r"\b(?:last year|this year|next year|last month|this month|next month|yesterday|today|tomorrow)\b", re.I
)
REL_TRANSLATION = {
    "last year": "작년",
    "this year": "올해",
    "next year": "내년",
    "last month": "지난달",
    "this month": "이번달",
    "next month": "다음달",
    "yesterday": "어제",
    "today": "오늘",
    "tomorrow": "내일",
}

ABS = re.compile(r"(?<!\d)(\d{4})년(?:\s*(\d{1,2})월(?:\s*(\d{1,2})일)?)?")
ISO = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
REL = re.compile(r"작년|지난해|올해|금년|내년|지난\s*달|이번\s*달|다음\s*달|어제|오늘|내일")
REF = re.compile(
    r"(?:참조|관련\s*문서|연계\s*규정|see also|reference|related document)\s*[:：]\s*([^\n.!?。;；]{2,80})",
    re.I,
)


def is_followup(question: str) -> bool:
    return bool(FOLLOWUP.match(question) or FOLLOWUP_EN.match(question))


class NumericFact(BaseModel):
    """원문을 검수한 사람이 입력하는 수치. 단위 변환이나 의미 추정은 하지 않는다."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    value: float = Field(allow_inf_nan=False, strict=True)
    unit: str = Field(min_length=1, max_length=30)


class Validity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_from: date
    effective_to: date | None = None
    subject: str = Field(min_length=1, max_length=100)
    facts: dict[str, NumericFact] = Field(default_factory=dict, max_length=50)

    @model_validator(mode="after")
    def ordered(self) -> Validity:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("유효 종료일은 시작일 이후여야 해요")
        return self


def rewrite(question: str, history: list[str], limit: int) -> tuple[str, dict[str, Any]]:
    q = question.strip()
    prior = [h.strip() for h in history[-limit:] if h.strip()]
    if not prior or RESET.match(q) or not is_followup(q):
        return q, {"selected": [], "reset": bool(prior), "reason": "독립 질문 또는 이력 없음"}
    for i in range(len(prior) - 1, -1, -1):
        if RESET.match(prior[i]) or not is_followup(prior[i]):
            prior = prior[i:]
            break
    return " ".join([*prior, q]), {"selected": prior, "reset": False, "reason": "명시적 후속 질문"}


def normalize_retry(question: str) -> str:
    """문장부호·한글 낱음절 띄어쓰기 정규화. 후보 부족 시만 사용한다."""
    normalized = " ".join(re.sub(r"[^\w\s]", " ", question).split())
    return re.sub(r"(?<!\S)[가-힣](?:\s+[가-힣])+(?!\S)", lambda m: "".join(m.group().split()), normalized)


def decompose(question: str, maximum: int) -> list[str]:
    pieces = [p.strip() for p in re.split(r"[;；\n]+|(?<=\?)\s+", question) if p.strip()]
    return pieces if 1 < len(pieces) <= maximum else [question]


def _month(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def has_time(question: str) -> bool:
    return bool(ISO.search(question) or ABS.search(question) or REL.search(question) or REL_EN.search(question))


def temporal(question: str, reference: date | None) -> tuple[date, date] | None:
    """기준일은 명시 입력만 사용하며 복수 기간은 추측하지 않는다."""
    iso = list(ISO.finditer(question))
    absolute = list(ABS.finditer(question))
    relative = list(REL.finditer(question)) + list(REL_EN.finditer(question))
    if len(iso) + len(absolute) + len(relative) != 1:
        return None
    try:
        if iso:
            d = date.fromisoformat(iso[0].group())
            return d, d
        if absolute:
            year, month, day = absolute[0].groups()
            y = int(year)
            if day is not None and month is not None:
                d = date(y, int(month), int(day))
                return d, d
            return _month(y, int(month)) if month else (date(y, 1, 1), date(y, 12, 31))
        if reference is None:
            return None
        raw = relative[0].group().lower()
        token = REL_TRANSLATION.get(raw, re.sub(r"\s", "", raw))
        if token in ("어제", "오늘", "내일"):
            d = reference + timedelta(days={"어제": -1, "오늘": 0, "내일": 1}[token])
            return d, d
        if token in ("작년", "지난해", "올해", "금년", "내년"):
            y = reference.year + (-1 if token in ("작년", "지난해") else 1 if token == "내년" else 0)
            return date(y, 1, 1), date(y, 12, 31)
        offset = {"지난달": -1, "이번달": 0, "다음달": 1}[token]
        ym = reference.year * 12 + reference.month - 1 + offset
        return _month(ym // 12, ym % 12 + 1)
    except (ValueError, OverflowError):
        return None


def filter_time(
    ids: list[str], revisions: dict[str, str], validity: dict[str, Validity], period: tuple[date, date] | None
) -> tuple[list[str], list[dict[str, str]]]:
    if period is None:
        return ids, []
    start, end = period
    kept = []
    dropped = []
    for cid in ids:
        meta = validity.get(revisions.get(cid, ""))
        if meta is None:
            dropped.append({"chunk_id": cid, "reason": "유효기간 미지정"})
        elif meta.effective_from > end or (meta.effective_to is not None and meta.effective_to < start):
            dropped.append({"chunk_id": cid, "reason": "유효기간 불일치"})
        else:
            kept.append(cid)
    return kept, dropped


def conflicts(
    revisions: list[str], validity: dict[str, Validity], period: tuple[date, date] | None
) -> list[dict[str, Any]]:
    """동일 주제의 유효기간 겹침만 경고한다. 내용 모순으로 단정하지 않는다."""
    out = []
    keys = sorted(set(revisions) & validity.keys())
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            x, y = validity[a], validity[b]
            if x.subject != y.subject:
                continue
            lo = max(x.effective_from, y.effective_from, period[0] if period else date.min)
            hi = min(x.effective_to or date.max, y.effective_to or date.max, period[1] if period else date.max)
            if lo <= hi:
                out.append(
                    {
                        "subject": x.subject,
                        "revisions": [a, b],
                        "overlap_from": lo.isoformat(),
                        "overlap_to": hi.isoformat(),
                    }
                )
    return out


def numeric_conflicts(overlaps: list[dict[str, Any]], validity: dict[str, Validity]) -> list[dict[str, Any]]:
    """기간이 겹치고 직접 입력된 동일 항목·동일 단위 수치가 다를 때만 표시한다."""
    out = []
    for overlap in overlaps:
        a, b = overlap["revisions"]
        x, y = validity[a].facts, validity[b].facts
        for key in sorted(x.keys() & y.keys()):
            if x[key].unit == y[key].unit and x[key].value != y[key].value:
                out.append(
                    {
                        **overlap,
                        "fact": key,
                        "unit": x[key].unit,
                        "values": [x[key].value, y[key].value],
                    }
                )
    return out


def linked_query(text: str) -> str | None:
    match = REF.search(text)
    return match.group(1).strip() if match else None


# Conservative opt-in English surface-form planning. No gold answers or inferred entities.
ENTITY_SPAN = re.compile(r"\b[A-Z][A-Za-z0-9'-]*(?:\s+(?:[A-Z][A-Za-z0-9'-]*|of|the|and)){0,5}\b")
PLAN_MARKER = re.compile(
    r"\b(?:who|which|whose|where)\b|\b(?:both|either|more than|less than|older|younger|"
    r"earlier|later|first|same|different|before|after|versus|compared)\b",
    re.I,
)
PLAN_STOP = {"who", "what", "which", "where", "when", "why", "how", "is", "are", "was", "were", "did", "do", "the", "a"}


def plan_queries(question: str, maximum: int) -> list[str]:
    """Keep original; add bounded entity and relation cues only for explicit complex forms."""
    original = question.strip()
    if not original or maximum <= 1 or not PLAN_MARKER.search(original):
        return [original]
    entities = []
    for match in ENTITY_SPAN.finditer(original):
        words = match.group().split()
        while words and words[0].casefold() in PLAN_STOP:
            words.pop(0)
        while words and words[-1].casefold() in {"and", "of", "the"}:
            words.pop()
        value = " ".join(words)
        if len(value) >= 3 and value.casefold() not in {e.casefold() for e in entities}:
            entities.append(value)
    # The original remains the first branch. Never manufacture a missing intermediate answer.
    result = [original]
    if len(entities) >= 2:
        result.extend(entities[: maximum - 1])
    elif entities:
        entity = entities[0]
        result.append(entity)
        # Explicit relative clause provides a second searchable relation.
        clauses = re.split(r"\b(?:who|which|whose|where)\b", original, flags=re.I)
        relation = next((part.strip(" ?,.") for part in clauses[1:] if len(part.split()) >= 3), "")
        if relation and entity.casefold() not in relation.casefold():
            result.append(entity + " " + relation)
    seen = set()
    unique = []
    for query in result:
        key = " ".join(query.casefold().split())
        if key and key not in seen:
            unique.append(query)
            seen.add(key)
    return unique[:maximum]
