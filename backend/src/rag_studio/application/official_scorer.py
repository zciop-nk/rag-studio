"""RETECO nDCG@10 로컬 어댑터. 주최 측 점수나 자체 locator 지표가 아니다.

주최 측 규격: https://datascienceuibk.github.io/RETECO/participate.html
실행 엔진: pytrec_eval API의 Terrier 포크. 원본 qrels와 TREC run을 직접 받는다.
"""

from __future__ import annotations

import hashlib
import importlib
import math
from contextlib import suppress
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


def parse_release(
    domain: ScorerDomain,
) -> tuple[dict[str, dict[str, int]], dict[str, dict[str, float]], dict[str, int]]:
    """원본 corpus ID를 입력한 경우 RETECO score_runs.py의 집계 정책을 적용한다."""
    assert domain.corpus_ids is not None
    corpus = set(domain.corpus_ids.split())
    if not corpus:
        raise invalid("원본 corpus의 전체 문서 ID가 필요해요")
    qrels: dict[str, dict[str, int]] = {}
    try:
        for line in domain.qrels.splitlines():
            if not line.strip():
                continue
            qid, _, docid, grade = line.split()
            rel = int(grade)
            docs = qrels.setdefault(qid, {})
            if rel < 0 or (docid in docs and docs[docid] != rel):
                raise ValueError("qrels")
            docs[docid] = rel
    except ValueError as exc:
        raise invalid("qrels 열과 음수가 아닌 relevance 및 충돌 여부를 확인하세요") from exc
    if not qrels:
        raise invalid("qrels에 채점할 topic이 없어요")
    run: dict[str, dict[str, float]] = {}
    seen: dict[str, set[str]] = {}
    ranked: dict[str, list[tuple[int, float]]] = {}
    counts = dict.fromkeys(
        (
            "malformed_lines",
            "unknown_topics",
            "duplicate_documents",
            "unknown_documents",
            "duplicate_ranks",
            "rank_score_disagreements",
        ),
        0,
    )
    for line in domain.run.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        try:
            qid, _, docid, rank, raw_score, _ = parts
            val = float(raw_score)
            if not math.isfinite(val):
                raise ValueError("score")
        except ValueError:
            counts["malformed_lines"] += 1
            continue
        if qid not in qrels:
            counts["unknown_topics"] += 1
            continue
        with suppress(ValueError):
            ranked.setdefault(qid, []).append((int(rank), val))
        ids = seen.setdefault(qid, set())
        if docid in ids:
            counts["duplicate_documents"] += 1
            continue
        ids.add(docid)
        if docid not in corpus:
            counts["unknown_documents"] += 1
            continue
        run.setdefault(qid, {})[docid] = val
    for entries in ranked.values():
        counts["duplicate_ranks"] += len(entries) - len({rank for rank, _ in entries})
        entries.sort()
        counts["rank_score_disagreements"] += sum(
            b > a for (_, a), (_, b) in zip(entries, entries[1:], strict=False)
        )
    return qrels, run, counts


def score(body: OfficialScorerInput) -> dict[str, Any]:
    size = sum(len(d.qrels.encode()) + len(d.run.encode()) + len((d.corpus_ids or "").encode()) for d in body.domains)
    if size > 2000000:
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
    release_mode = all(d.corpus_ids is not None for d in body.domains)
    if not release_mode and any(d.corpus_ids is not None for d in body.domains):
        raise invalid("모든 도메인에 corpus ID를 제공하거나 모두 생략하세요")
    rows = []
    for d in body.domains:
        if release_mode:
            qrels, run, counts = parse_release(d)
        else:
            qrels, run = parse(d)
            counts = {}
        evaluated = scorer.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(run) if run else {}
        if not release_mode and set(evaluated) != set(qrels):
            raise invalid("채점 엔진이 일부 topic을 반환하지 않았어요")
        values = [float(evaluated.get(qid, {}).get("ndcg_cut_10", 0.0)) for qid in qrels]
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
            raise invalid("채점 엔진이 유효하지 않은 점수를 반환했어요")
        rows.append(
            {
                "domain": d.name.strip(),
                "topics": len(values),
                "ndcg_at_10": mean(values),
                "qrels_sha256": hashlib.sha256(d.qrels.encode()).hexdigest(),
                "run_sha256": hashlib.sha256(d.run.encode()).hexdigest(),
                "corpus_ids_sha256": hashlib.sha256(d.corpus_ids.encode()).hexdigest() if d.corpus_ids else None,
                "topics_with_results": len(run),
                "warnings": counts,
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
        "scoring_policy": "reteco_release_input" if release_mode else "strict_input",
        "domain_coverage_verified": False,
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
