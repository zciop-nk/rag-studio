"""로컬 E5를 이용한 모든 적격 문항 쌍의 유사도 비교. 동일 의미 확정 판정은 아니다."""

from __future__ import annotations

import heapq
import math
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import DomainError
from ..storage.models_data import EvalCaseRow, Job
from . import datasets, final_test, jobs, pipelines

MAX_CASES = 2000
MAX_RESULTS = 200
BLOCK = 64


def eligible(s: Session, pid: str, did: str) -> list[EvalCaseRow]:
    datasets.get_dataset(s, pid, did)
    return [
        c
        for c in datasets.cases_of(s, did)
        if c.review_status != "excluded" and c.source_split != "test" and c.split != "test"
    ]


def submit(s: Session, pid: str, did: str, threshold: float) -> Job:
    if not math.isfinite(threshold) or not 0.5 <= threshold <= 1:
        raise DomainError("VALIDATION_ERROR", "유사도 기준은 0.5~1이어야 해요", status_code=422)
    final_test.lock(s)
    cases = eligible(s, pid, did)
    if not 2 <= len(cases) <= MAX_CASES:
        raise DomainError("SEMANTIC_SIZE", "적격 문항 2~2000개까지 비교할 수 있어요", status_code=422)
    if final_test.used_question_hashes(s, pid, final_test.hashes(cases)):
        raise DomainError("FINAL_TEST_USED", "최종 평가에 예약된 문항이 포함돼 있어요", status_code=409)
    revision = pipelines.local_embedding_revision()
    if revision is None:
        raise DomainError("MODEL_UNAVAILABLE", "모델 라이브러리에서 E5 모델을 설치하세요", status_code=422)
    previous = latest_job(s, pid, did)
    if previous and previous.status in ("queued", "running"):
        raise DomainError("AI_BUSY", "이미 의미 유사도 비교가 실행 중이에요", status_code=409)
    return jobs.submit(
        s,
        pid,
        "questions.semantic_scan",
        {
            "dataset_id": did,
            "case_hashes": {c.id: datasets.case_fingerprint(c) for c in cases},
            "model_revision": revision,
            "threshold": threshold,
        },
    )


def latest_job(s: Session, pid: str, did: str) -> Job | None:
    return next(
        (
            j
            for j in s.scalars(
                select(Job)
                .where(Job.project_id == pid, Job.kind == "questions.semantic_scan")
                .order_by(Job.created_at.desc(), Job.id.desc())
            )
            if j.params.get("dataset_id") == did
        ),
        None,
    )


def status(s: Session, pid: str, did: str) -> dict[str, Any] | None:
    cases = eligible(s, pid, did)
    job = latest_job(s, pid, did)
    if job is None:
        return None
    return {
        "job_id": job.id,
        "status": job.status,
        "error": job.error,
        "progress_done": job.progress_done,
        "progress_total": job.progress_total,
        "threshold": job.params["threshold"],
        "model_revision": job.params["model_revision"],
        "stale": {c.id: datasets.case_fingerprint(c) for c in cases} != job.params["case_hashes"],
        "result": job.params.get("result"),
    }


def compare_block(
    vectors: np.ndarray, start: int, threshold: float, best: list[tuple[float, int, int]]
) -> tuple[int, int]:
    end = min(start + BLOCK, len(vectors))
    scores = vectors[start:end] @ vectors.T
    matched = examined = 0
    for offset, row in enumerate(scores):
        i = start + offset
        examined += len(vectors) - i - 1
        for j in np.flatnonzero(row[i + 1 :] >= threshold) + i + 1:
            matched += 1
            value = (min(1.0, float(row[j])), i, int(j))
            if len(best) < MAX_RESULTS:
                heapq.heappush(best, value)
            elif value > best[0]:
                heapq.heapreplace(best, value)
    return examined, matched


@jobs.handler("questions.semantic_scan")
def run(ctx: jobs.JobContext) -> None:
    did = ctx.params["dataset_id"]
    with ctx.db.session() as s:
        cases = eligible(s, ctx.project_id, did)
        if {c.id: datasets.case_fingerprint(c) for c in cases} != ctx.params["case_hashes"]:
            raise DomainError("AI_PLAN_CHANGED", "문항이 변경됐어요. 새 비교를 시작하세요", status_code=409)
        if final_test.used_question_hashes(s, ctx.project_id, final_test.hashes(cases)):
            raise DomainError("FINAL_TEST_USED", "최종 평가에 예약된 문항이 포함돼 있어요", status_code=409)
        ids = [c.id for c in cases]
        questions = [c.question for c in cases]
    if pipelines.local_embedding_revision() != ctx.params["model_revision"]:
        raise DomainError("MODEL_CHANGED", "설치된 모델 리비전이 달라졌어요", status_code=409)
    embedder = pipelines.embedder_factory("onnx.e5_small_q8")
    if embedder.revision != ctx.params["model_revision"]:
        raise DomainError("MODEL_CHANGED", "실행 모델 리비전이 달라졌어요", status_code=409)
    batches: list[np.ndarray] = []
    best: list[tuple[float, int, int]] = []
    examined = matched = 0
    offsets = list(range(0, len(ids), BLOCK))
    vectors: np.ndarray | None = None
    steps = [f"embed:{i}" for i in offsets] + [f"compare:{i}" for i in offsets]
    for step in ctx.items(steps):
        phase, raw = step.split(":")
        start = int(raw)
        if phase == "embed":
            batches.append(embedder.embed(questions[start : start + BLOCK], kind="query"))
            continue
        if vectors is None:
            vectors = np.vstack(batches)
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            if not np.isfinite(vectors).all() or np.any(norms <= 0):
                raise DomainError("EMBEDDING_INVALID", "유효한 임베딩을 얻지 못했어요", status_code=422)
            vectors = vectors / norms
        count, hits = compare_block(vectors, start, ctx.params["threshold"], best)
        examined += count
        matched += hits
    expected = len(ids) * (len(ids) - 1) // 2
    if examined != expected:
        raise DomainError("SEMANTIC_INCOMPLETE", "일부 문항 쌍이 비교되지 않았어요", status_code=409)
    with ctx.db.session() as s:
        job = jobs.get_job(s, ctx.job_id)
        job.params = {
            **job.params,
            "result": {
                "cases": len(ids),
                "pairs_examined": examined,
                "pairs_expected": expected,
                "matches": matched,
                "truncated": matched > MAX_RESULTS,
                "model_id": embedder.model_id,
                "candidates": [
                    {"a": ids[i], "b": ids[j], "similarity": round(score, 6)}
                    for score, i, j in sorted(best, reverse=True)
                ],
            },
        }
    ctx.event("log", "적격 문항 쌍 전수 유사도 비교 완료", {"pairs_examined": examined, "matches": matched})
