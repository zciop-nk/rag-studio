"""결정적 정답 문자열 비교. 사실 정확성이나 의미 동등성을 보장하지 않는다."""

from __future__ import annotations

import unicodedata
from collections import Counter

from ..domain.schemas import MetricStatus, MetricValue

ANSWER_TEXT_METRICS = ("answer_exact_match", "answer_char_f1")


def normalize(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def text_values(
    answer: str | None,
    reference: str | None,
    answerable: bool,
    status: str | None,
    error: str | None,
) -> dict[str, MetricValue]:
    ref = normalize(reference or "")
    if not answerable or not ref:
        value = MetricValue(status=MetricStatus.EXCLUDED, reason="답변 가능·검수 정답 문자열 필요")
    elif error:
        value = MetricValue.failed(error)
    elif status == "abstained":
        value = MetricValue(status=MetricStatus.SCORED, value=0.0)
    elif answer is None:
        value = MetricValue(status=MetricStatus.UNSUPPORTED, reason="답변 문자열 없음")
    else:
        actual = normalize(answer)
        overlap = sum((Counter(actual) & Counter(ref)).values())
        return {
            "answer_exact_match": MetricValue(status=MetricStatus.SCORED, value=float(actual == ref)),
            "answer_char_f1": MetricValue(status=MetricStatus.SCORED, value=2 * overlap / (len(actual) + len(ref))),
        }
    return dict.fromkeys(ANSWER_TEXT_METRICS, value)
