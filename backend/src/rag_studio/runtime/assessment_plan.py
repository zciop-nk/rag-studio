"""공식 채점 규격과 자체 제품 검증을 구분하는 계획 계약."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Mode = Literal["internal", "benchmark", "product", "mixed"]
QuestionSource = Literal["unknown", "provided", "none", "partial"]
Metric = Literal["ndcg", "recall", "mrr", "hit", "precision", "map"]


class AssessmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Mode = "internal"
    question_source: QuestionSource = "unknown"
    rules: str = Field(default="", max_length=24000)
    official_criteria: str = Field(default="", max_length=6000)
    source_name: str = Field(default="", max_length=255)
    primary_metric: Metric = "ndcg"
    k: int = Field(default=5, ge=1, le=100)


def build_plan(brief: AssessmentInput) -> dict[str, object]:
    """가중치·공식 점수를 추정하지 않는다. 선택한 검색 지표와 심사 기준은 별개."""
    benchmark = brief.mode in ("benchmark", "mixed")
    product = brief.mode in ("product", "mixed", "internal")
    steps = []
    if benchmark:
        steps.extend(
            [
                "공식 입력·출력 계약, 평가 API, 지표 정의·가중치·제약을 원문과 대조",
                "제공된 공개 dev 문항을 가져오고 정답·근거·문항 ID를 검수",
                "공식 scorer와 동일 조건인지 별도 검증하고 숨겨진 test는 추측하거나 튜닝하지 않기",
            ]
        )
    if product:
        steps.extend(
            [
                "사용자·업무 시나리오별 성공 기준과 실패 허용 범위 정의",
                "대표 질문·경계 사례·근거 없는 질문의 자체 평가셋 생성 및 사람 검수",
                "검색 품질·답변 근거·과업 완료·지연·비용을 각각 평가",
                "데모 시나리오와 실제 개선 전후 증거 준비, 심사위원 판단은 별도",
            ]
        )
    if brief.question_source in ("none", "partial", "unknown"):
        steps.append("제공되지 않은 평가 문항은 자체 검증용으로 작성하고 공식 문항으로 표시하지 않기")
    return {
        **brief.model_dump(mode="json"),
        "official_criteria_status": "user_entered_unverified" if brief.official_criteria else "not_entered",
        "official_score": None,
        "internal_search": {
            "primary_metric": brief.primary_metric,
            "k": brief.k,
            "status": "unmeasured",
            "scope": "내부 검색 실험이며 공식 점수나 제품 심사 총점이 아님",
        },
        "product_checks": (
            ["과업 완료", "답변 사실성·근거", "사용성", "응답 시간·비용", "실패·보류", "재현 가능성"]
            if product
            else []
        ),
        "steps": steps,
    }
