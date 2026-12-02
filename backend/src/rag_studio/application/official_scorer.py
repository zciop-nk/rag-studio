"""RETECO nDCG@10 로컬 어댑터. 주최 측 점수나 자체 locator 지표가 아니다.

주최 측 규격: https://datascienceuibk.github.io/RETECO/participate.html
실행 엔진: pytrec_eval API의 Terrier 포크. 원본 qrels와 TREC run을 직접 받는다.
"""

from __future__ import annotations

import hashlib
import importlib
import math
from importlib.metadata import version
from statistics import mean
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.step09 import OfficialScorerInput, ScorerDomain
from ..errors import DomainError
from ..storage.models_data import OfficialScoreRow
from . import jobs
from .projects import get_project

PACKAGE = "pytrec-eval-terrier"


def invalid(message: str) -> DomainError:
    return DomainError("SCORER_INPUT", message, status_code=422)


def parse(domain: ScorerDomain) -> tuple[dict[str, dict[str, int]], dict[str, dict[str, float]]]:
    qrels: dict[str, dict[str, int]] = {}
    run: dict[str, dict[str, float]] = {}
    ranks: dict[str, dict[int, float]] = {}
    try:
        for line in domain.qrels.splitlines():
            if not line.strip():
                continue
            qid, _, docid, grade = line.split()
            rel = int(grade)
            docs = qrels.setdefault(qid, {})
            if docid in docs or not 0 <= rel <= 100:
                raise ValueError("qrels")
            docs[docid] = rel
        for line in domain.run.splitlines():
            if not line.strip():
                continue
            qid, q0, docid, rank, score, _tag = line.split()
            pos, val = int(rank), float(score)
            docs = run.setdefault(qid, {})
            positions = ranks.setdefault(qid, {})
            if q0 != "Q0" or docid in docs or pos < 1 or pos in positions or not math.isfinite(val):
                raise ValueError("run")
            docs[docid] = val
            positions[pos] = val
        for positions in ranks.values():
            ordered = sorted(positions)
            if ordered != list(range(1, len(positions) + 1)):
                raise ValueError("rank")
            vals = [positions[r] for r in ordered]
            if any(a <= b for a, b in zip(vals, vals[1:], strict=False)):
                raise ValueError("score order")
    except ValueError as exc:
        raise invalid("qrels 4열/run 6열, 중복 없는 ID·연속 rank·엄격한 내림차순 유한 점수를 확인하세요") from exc
    if not qrels or set(run) != set(qrels):
        raise invalid("누락·추가 topic 없이 qrels와 run의 topic ID가 모두 같아야 해요")
    return qrels, run


def score(body: OfficialScorerInput) -> dict[str, Any]:
    if sum(len(d.qrels.encode()) + len(d.run.encode()) for d in body.domains) > 2000000:
        raise invalid("도메인 전체 입력은 2MB까지 가능해요")
    if len({d.name.strip() for d in body.domains}) != len(body.domains) or any(
        not d.name.strip() for d in body.domains
    ):
        raise invalid("도메인 이름은 비어 있지 않고 중복되지 않아야 해요")
    try:
        scorer = importlib.import_module("pytrec_eval")
        engine_version = version(PACKAGE)
    except (ImportError, OSError) as exc:
        raise DomainError("SCORER_UNAVAILABLE", "채점 엔진을 설치한 뒤 실행하세요", status_code=503) from exc
    rows = []
    for d in body.domains:
        qrels, run = parse(d)
        evaluated = scorer.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(run)
        if set(evaluated) != set(qrels):
            raise invalid("채점 엔진이 일부 topic을 반환하지 않았어요")
        values = [float(v["ndcg_cut_10"]) for v in evaluated.values()]
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
            raise invalid("채점 엔진이 유효하지 않은 점수를 반환했어요")
        rows.append(
            {
                "domain": d.name.strip(),
                "topics": len(values),
                "ndcg_at_10": mean(values),
                "qrels_sha256": hashlib.sha256(d.qrels.encode()).hexdigest(),
                "run_sha256": hashlib.sha256(d.run.encode()).hexdigest(),
            }
        )
    return {
        "benchmark": body.benchmark,
        "subtrack": body.subtrack,
        "split": body.split,
        "release": body.release,
        "metric": "nDCG@10",
        "engine": PACKAGE,
        "engine_version": engine_version,
        "scope": "local_user_input",
        "organizer_verified": False,
        "macro": mean(r["ndcg_at_10"] for r in rows),
        "domains": rows,
    }


def out(row: OfficialScoreRow) -> dict[str, Any]:
    return {"id": row.id, "created_at": row.created_at, **row.result}


def create(s: Session, pid: str, body: OfficialScorerInput) -> dict[str, Any]:
    get_project(s, pid)
    row = OfficialScoreRow(id=jobs.new_id("score"), project_id=pid, result=score(body))
    s.add(row)
    s.flush()
    return out(row)


def history(s: Session, pid: str) -> list[dict[str, Any]]:
    get_project(s, pid)
    rows = s.scalars(
        select(OfficialScoreRow).where(OfficialScoreRow.project_id == pid).order_by(OfficialScoreRow.created_at.desc())
    )
    return [out(row) for row in rows]
