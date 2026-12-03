"""질문 원본을 내부 평가셋 행으로 변환한다. 정답을 추측하지 않는다."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from ..errors import DomainError


def convert(text: str, fmt: str) -> list[dict[str, Any]]:
    if len(text) > 1_000_000:
        raise DomainError("IMPORT_INVALID", "질문 원문은 100만 자 이하여야 해요", status_code=422)
    try:
        if fmt == "json":
            raw = json.loads(text)
            if isinstance(raw, dict):
                raw = raw.get("questions", raw.get("rows", [raw]))
        elif fmt == "jsonl":
            raw = [json.loads(line) for line in text.splitlines() if line.strip()]
        elif fmt == "csv":
            raw = list(csv.DictReader(io.StringIO(text)))
        elif fmt == "text":
            raw = [
                re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", line).strip()
                for line in text.splitlines()
                if line.strip()
            ]
        else:
            raise ValueError("형식 미지원")
        if not isinstance(raw, list) or len(raw) > 2000:
            raise ValueError("질문 배열은 최대 2,000개")
        out = []
        for item in raw:
            if isinstance(item, str):
                item = {"question": item}
            if not isinstance(item, dict):
                raise ValueError("질문 행 형식 오류")
            q = item.get("question") or item.get("query") or item.get("질문") or item.get("문항")
            if not isinstance(q, str) or not q.strip():
                if fmt == "csv" and any(key in item for key in ("question", "query", "질문", "문항")):
                    out.append({"question": ""})
                    continue
                raise ValueError("질문 열 또는 질문 문자열 필요")
            answer = item.get("reference_answer") or item.get("answer") or item.get("정답") or None
            if answer is not None and not isinstance(answer, str):
                raise ValueError("정답은 문자열이어야 함")
            answerable = item.get("answerable", True)
            if isinstance(answerable, str):
                answerable = answerable.strip().casefold() not in ("false", "0", "no", "아니오")
            if not isinstance(answerable, bool):
                raise ValueError("answerable 형식 오류")
            quotes = item.get("gold_quotes") or []
            if item.get("gold_doc") and item.get("gold_quote"):
                quotes = [{"doc": item["gold_doc"], "quote": item["gold_quote"]}]
            if not isinstance(quotes, list) or any(
                not isinstance(g, dict) or not isinstance(g.get("doc"), str) or not isinstance(g.get("quote"), str)
                for g in quotes
            ):
                raise ValueError("근거 형식 오류")
            qtype = item.get("type") or item.get("qtype") or None
            group = item.get("group") or item.get("group_id") or None
            if qtype is not None and (not isinstance(qtype, str) or len(qtype) > 40):
                raise ValueError("질문 유형 형식 오류")
            if group is not None and (not isinstance(group, str) or len(group) > 80):
                raise ValueError("문항 그룹 형식 오류")
            row = {
                "question": q.strip(),
                "reference_answer": answer,
                "answerable": answerable,
                "type": qtype,
                "group": group,
                "gold_quotes": quotes,
            }
            out.append(row)
        if not out:
            raise ValueError("질문 없음")
        return out
    except (ValueError, TypeError, csv.Error) as exc:
        raise DomainError("IMPORT_INVALID", f"질문 원문을 확인하세요: {exc}", status_code=422) from exc
