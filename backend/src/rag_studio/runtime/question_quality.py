"""문항 품질의 결정적 검사 및 후보 경고. 의미·정답 검증의 대체물이 아니다."""

from __future__ import annotations

import re
import unicodedata


def _normalized(text: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", text).casefold())


def _grams(text: str) -> set[str]:
    normalized = _normalized(text)
    return {normalized[i : i + 3] for i in range(len(normalized) - 2)}


def near_duplicate(question: str, previous: list[str]) -> bool:
    grams = _grams(question)
    if len(grams) < 8:
        return False
    for other in previous:
        candidate = _grams(other)
        if candidate and len(grams & candidate) / len(grams | candidate) >= 0.88:
            return True
    return False


def flags(question: str, answer: str, kind: str, previous: list[str]) -> list[str]:
    out: list[str] = []
    if near_duplicate(question, previous):
        out.append("near_duplicate")
    normalized_answer = _normalized(answer)
    if len(normalized_answer) >= 8 and normalized_answer in _normalized(question):
        out.append("answer_in_question")
    if kind in ("unanswerable", "false_premise", "adversarial"):
        out.append("whole_corpus_absence_unverified")
    if kind == "context":
        out.append("context_semantics_unverified")
    return out
