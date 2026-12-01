"""엔진 인터페이스 (PLAN.md PART 12 '엔진 인터페이스').

어댑터는 이 Protocol을 구현하고 메타(이름·라이선스·필요 모델·비용 여부·local_only)를 함께 등록한다.
RagTarget이 내부 파이프라인과 외부 RAG를 같은 평가 경로로 묶는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .schemas import Candidate, Locator, MetricValue, Run


@dataclass(frozen=True)
class AdapterMeta:
    name: str
    license: str
    requires_models: tuple[str, ...] = ()
    paid: bool = False
    local_only: bool = False  # True면 Vercel 모드에서 '로컬 전용'으로 비활성(CLAUDE.md 절대 규칙 9)


@dataclass(frozen=True)
class Block:
    """파서 출력 단위: 텍스트와 원문 위치."""

    text: str
    locator: Locator
    kind: str = "text"  # text | table | heading | ocr


@dataclass(frozen=True)
class Evidence:
    chunk_id: str
    text: str
    locator: Locator


@dataclass(frozen=True)
class Budget:
    limit: float  # 0이면 유료 호출 0회
    spent: float = 0.0

    @property
    def remaining(self) -> float:
        return max(0.0, self.limit - self.spent)


@dataclass(frozen=True)
class Answer:
    text: str | None
    citations: tuple[str, ...] = ()  # Evidence.chunk_id
    abstained: bool = False
    cost: float | None = None
    cost_is_estimate: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class Parser(Protocol):
    meta: AdapterMeta

    def parse(self, data: bytes, *, document_id: str, revision_id: str) -> Sequence[Block]: ...


@runtime_checkable
class Embedder(Protocol):
    meta: AdapterMeta
    model_id: str
    revision: str
    dim: int

    def embed(self, texts: Sequence[str], *, kind: str = "passage") -> Sequence[Sequence[float]]: ...


@runtime_checkable
class Retriever(Protocol):
    meta: AdapterMeta

    def search(self, q: str, k: int, filter: Mapping[str, Any] | None = None) -> Sequence[Candidate]: ...


@runtime_checkable
class Generator(Protocol):
    meta: AdapterMeta

    def answer(self, q: str, evidence: Sequence[Evidence], budget: Budget) -> Answer: ...


@runtime_checkable
class EvalCase(Protocol):
    case_id: str
    question: str
    answerable: bool
    gold_locators: Sequence[Locator]


@runtime_checkable
class Metric(Protocol):
    metric_id: str
    version: str

    def score(self, case: EvalCase, res: Run) -> MetricValue: ...


@runtime_checkable
class RagTarget(Protocol):
    """내부 파이프라인·외부 RAG 공통. capabilities에 없는 값은 Metric이 unsupported를 돌려준다."""

    target_id: str
    capabilities: frozenset[str]  # 예: {"answer", "citations", "candidates", "locators"}

    def run(self, case: EvalCase) -> Run: ...
