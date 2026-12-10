"""Local, evidence-backed project ideas. A heuristic, not a semantic classifier or quality score."""

from __future__ import annotations

from typing import Any

RULES = (
    (
        "technical",
        "문제 해결 도우미",
        "매뉴얼에서 오류 원인과 해결 절차를 찾아주는 도우미",
        ("매뉴얼", "오류", "고장", "설치", "점검", "manual", "troubleshoot", "maintenance", "error code"),
        "오류가 발생하면 어떤 절차로 해결하나요?",
    ),
    (
        "temporal",
        "규정·정책 안내",
        "규정의 조건과 적용 시점을 찾아주는 안내 서비스",
        ("규정", "시행일", "개정", "유효기간", "정책", "policy", "effective date", "regulation"),
        "현재 적용되는 규정과 조건은 무엇인가요?",
    ),
    (
        "complex",
        "여러 자료 비교 도우미",
        "여러 문서의 조건과 관련 근거를 함께 찾아주는 서비스",
        ("비교", "참조", "의존", "관련 문서", "compare", "cross-reference", "related documents"),
        "두 자료의 공통점과 차이점은 무엇인가요?",
    ),
    (
        "semantic",
        "지식 탐색 도우미",
        "자료의 핵심 내용과 관련 개념을 찾아주는 서비스",
        ("연구", "논문", "분석", "보고서", "research", "study", "abstract", "report"),
        "이 자료에서 설명하는 핵심 개념은 무엇인가요?",
    ),
)


def suggest(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ideas: list[dict[str, Any]] = []
    for task, title, purpose, signals, question in RULES:
        evidence = []
        seen: set[str] = set()
        for doc in documents:
            if doc["revision_id"] in seen:
                continue
            text = doc["text"]
            folded = text.casefold()
            match = next((signal for signal in signals if signal in folded), None)
            if match is None:
                continue
            # Find on the original string as casefold can change character counts.
            pos = next((i for i in range(len(text)) if text[i : i + len(match)].casefold() == match), -1)
            if pos < 0:
                continue
            start, end = max(0, pos - 60), min(len(text), pos + len(match) + 100)
            offset = doc.get("offset", 0)
            seen.add(doc["revision_id"])
            evidence.append(
                {
                    "document_id": doc["document_id"],
                    "revision_id": doc["revision_id"],
                    "name": doc["name"],
                    "char_start": offset + start,
                    "char_end": offset + end,
                    "excerpt": text[start:end],
                    "signal": match,
                }
            )
            if len(evidence) == 3:
                break
        if evidence:
            ideas.append(
                {
                    "task": task,
                    "title": title,
                    "purpose": purpose,
                    "example_question": question,
                    "evidence": evidence,
                    "status": "hypothesis",
                }
            )
    ideas.sort(key=lambda item: (-len(item["evidence"]), item["task"]))
    if documents:
        doc = documents[0]
        excerpt = doc["text"][:160]
        ideas.append(
            {
                "task": "general",
                "title": "내 자료에 질문하기",
                "purpose": "업로드한 자료에서 질문의 답과 근거를 찾아주는 서비스",
                "example_question": "이 자료에 어떤 내용이 있나요?",
                "evidence": [
                    {
                        "document_id": doc["document_id"],
                        "revision_id": doc["revision_id"],
                        "name": doc["name"],
                        "char_start": doc.get("offset", 0),
                        "char_end": doc.get("offset", 0) + len(excerpt),
                        "excerpt": excerpt,
                        "signal": None,
                    }
                ],
                "status": "hypothesis",
            }
        )
    return ideas
