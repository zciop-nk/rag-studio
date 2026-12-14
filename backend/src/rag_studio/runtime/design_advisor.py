"""목적과 자료를 실제 비교 가능한 검색 설계 가설로 변환한다. 품질을 예측하거나 보장하지 않는다."""

from __future__ import annotations

import copy
from typing import Any

TASKS: dict[str, dict[str, Any]] = {
    "technical": {
        "label": "기술지원·매뉴얼",
        "signals": ("프린터", "매뉴얼", "고장", "오류 코드", "트러블슈팅", "기술지원", "maintenance", "troubleshoot"),
        "metrics": ["recall@5", "mrr@5", "abstention_accuracy"],
        "cases": ["모델명·오류 코드", "절차의 모든 단계", "후속 질문", "지원하지 않는 모델", "근거 없는 요청"],
        "next": ["모델별 메타데이터 필터", "실제 Dense/Cross-Encoder 비교", "절차 단계별 근거 검수"],
    },
    "temporal": {
        "label": "규정·시행일·버전 비교",
        "signals": ("시행일", "유효기간", "개정", "시간 추론", "작년", "올해", "보증 정책", "temporal", "tempo"),
        "metrics": ["recall@5", "ndcg@5", "abstention_accuracy"],
        "cases": ["개정 전후", "기간 경계", "경과 규정", "다중 기간", "상충 문서"],
        "next": ["리비전별 시행일·종료일·주제 검수", "기준일 명시", "다중 기간 및 조건별 근거 평가"],
    },
    "conversation": {
        "label": "대화형 검색",
        "signals": ("대화", "후속 질문", "멀티턴", "맥락", "recor", "conversation", "multi-turn"),
        "metrics": ["recall@5", "mrr@5", "turn_recall"],
        "cases": ["독립 질문", "지시어", "생략 모델명", "주제 전환", "이전 맥락 충돌"],
        "next": ["현재 질문만·전체 이력·선별 이력 기준선 비교", "그룹 단위 split", "이전 답변 검증"],
    },
    "complex": {
        "label": "복합 질문·근거 연결",
        "signals": ("복합", "multi-hop", "다중 근거", "멀티홉", "근거 연결", "reteco", "multi hop"),
        "metrics": ["recall@5", "ndcg@5", "all_evidence_coverage"],
        "cases": ["두 개 이상 근거", "문서 간 참조", "조건 누락", "잘못된 연결", "근거 충돌"],
        "next": ["하위 질문별 gold 근거", "Multi-hop 독립 효과 비교", "조건별 충족률 구현·검증"],
    },
    "semantic": {
        "label": "의미 검색·문서 탐색",
        "signals": ("의미 검색", "유사 질문", "문서 탐색", "semantic", "벡터 검색", "beir"),
        "metrics": ["ndcg@5", "recall@5", "mrr@5"],
        "cases": ["표현이 다른 질의", "동의어", "유사하지만 다른 문서", "긴 문서", "검색 불가 질문"],
        "next": ["실제 임베딩 모델 설치·고정", "BM25·Dense·Hybrid 비교", "Cross-Encoder 및 RAM 실측"],
    },
    "general": {
        "label": "일반 문서 검색",
        "signals": (),
        "metrics": ["recall@5", "ndcg@5", "mrr@5"],
        "cases": ["정확한 용어", "표현 변형", "여러 문서", "근거 없음"],
        "next": ["대표 질문과 정답 근거 검수", "실제 사용자·심사 기준 입력"],
    },
}


def classify(purpose: str, task: str) -> tuple[str, list[str], list[str]]:
    if task != "auto":
        return task, [], []
    folded = purpose.casefold()
    matched = {name: [signal for signal in item["signals"] if signal in folded] for name, item in TASKS.items()}
    hits = [name for name, signals in matched.items() if signals]
    if not hits:
        return "general", [], []
    selected = max(hits, key=lambda name: len(matched[name]))
    return selected, matched[selected], hits


def adapt(result: dict[str, Any], purpose: str, task: str, priority: str) -> dict[str, Any]:
    """기존 빠른 시작·균형을 통제 기준선으로 두고 세 번째 가설만 목적에 맞게 변경."""
    selected, signals, matches = classify(purpose, task)
    rule = TASKS[selected]
    hypothesis = result["candidates"][2]
    spec = hypothesis["spec"]
    query_id = "q"
    nodes: list[dict[str, Any]] = spec["nodes"]
    lane: list[str] = spec["lanes"]["online"]

    def add_query(node_id: str, kind: str, params: dict[str, Any]) -> None:
        nonlocal query_id
        nodes.append({"id": node_id, "type": kind, "params": params})
        spec["edges"] = [[node_id if src == query_id else src, dst] for src, dst in spec["edges"]]
        spec["edges"].append([query_id, node_id])
        lane.insert(lane.index(query_id) + 1, node_id)
        query_id = node_id

    if selected in ("technical", "conversation"):
        add_query("context", "query.context", {"max_turns": 3})
        hypothesis["reasons"].append("실험적 이전 질문 선별을 포함해 후속 질문의 검색 효과를 비교")
        hypothesis["tradeoffs"].append("현재 규칙은 생략 정보와 이전 답변 복원을 보장하지 않음")
    if selected in ("temporal", "complex"):
        add_query("decompose", "query.decompose", {"max_queries": 3})
        hypothesis["reasons"].append("실험적 하위 질의 분해를 포함해 복수 근거의 누락을 비교")
        hypothesis["tradeoffs"].append("복수 기간·의미 기반 분해는 미지원, 시간 필터는 검수된 유효기간 필요")
    if selected == "semantic":
        add_query("expand", "query.expand", {"method": "keywords", "max_queries": 2})
        hypothesis["reasons"].append("질의 확장 가설을 비교하되 실제 의미 검색은 모델 준비 후 별도 평가")
        hypothesis["tradeoffs"].append("BM25+TF-IDF이며 Dense 또는 Cross-Encoder가 아님")
    if selected == "complex" and result["stats"].get("reference_signal_chunks", 0) and result["stats"]["documents"] > 1:
        # Compare a graph-only intervention without hiding its added evidence behind a reranker.
        base = copy.deepcopy(result["candidates"][0]["spec"])
        retrieve = next(node for node in base["nodes"] if node["type"] == "retrieve.bm25")
        retrieve["type"] = "retrieve.graph"
        retrieve["params"].update(seed_k=2, max_depth=2, additions=1)
        hypothesis["spec"] = base
        hypothesis["reasons"] = ["자료에 명시 참조가 있어 원문 관계 검색을 별도 후보로 비교"]
        hypothesis["tradeoffs"] = ["제목·참조 기반 관계만 지원하며 기존 순위 또는 정답률 향상은 미검증"]
    if selected == "semantic" and result["stats"].get("dense_ready") and result["profile"] != "low":
        base = copy.deepcopy(result["candidates"][1]["spec"])
        for node in base["nodes"]:
            if node["type"] == "index.sparse":
                node.update(type="index.dense", params={"embedder": "onnx.e5_small_q8"})
            elif node["type"] == "retrieve.sparse":
                node["type"] = "retrieve.dense"
        hypothesis["spec"] = base
        hypothesis["reasons"] = ["설치된 E5 모델의 실제 의미 검색과 BM25를 RRF로 결합해 비교"]
        hypothesis["tradeoffs"] = ["로컬 임베딩 모델 설치 상태·색인 시간·메모리·검색 품질을 확인해야 함"]
    if selected == "technical":
        nodes.append({"id": "parent", "type": "expand.parent", "params": {"window": 1}})
        spec["edges"].append(["rerank", "parent"])
        lane.append("parent")
        hypothesis["reasons"].append("절차 문맥 보존을 위해 앞뒤 청크 확장")
    # 저사양·속도 우선은 기준선부터, 품질 또는 목적이 명확하면 목적별 가설을 먼저 검증한다.
    if result["profile"] == "low" or priority == "latency" or result["stats"]["chunks"] > 5000:
        result["recommended"] = "fast"
    elif priority == "quality" or selected != "general":
        result["recommended"] = "quality"
    if (
        any(node["type"] in ("retrieve.graph", "retrieve.dense") for node in hypothesis["spec"]["nodes"])
        and priority != "quality"
        and result["recommended"] == "quality"
    ):
        result["recommended"] = "balanced"
    hypothesis["label"] = "목적별 검증 가설"
    result["rule_version"] = "2.1"
    result["design"] = {
        "purpose": purpose,
        "task": selected,
        "task_label": rule["label"],
        "classification": "explicit" if task != "auto" else "keyword_heuristic",
        "matched_signals": signals,
        "other_matches": [name for name in matches if name != selected],
        "priority": priority,
        "metrics": rule["metrics"],
        "case_types": rule["cases"],
        "prerequisites": rule["next"],
        "available_comparison": "고정 스냅샷·검수 dev 문항·검색 k=5 · 외부 모델 호출 없음",
        "status": "hypothesis",
    }
    return result
