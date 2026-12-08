"""원격 탭 기반 작업 조각. 실제 평가 결과와 체크포인트를 동일 트랜잭션에 저장한다."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import DomainError
from ..storage.db import Database
from ..storage.files import FileStore
from ..storage.models_data import CaseResultRow, EvalCaseRow, EvaluationRow, Job, JobCheckpointRow, JobEvent
from . import evaluations, jobs


def pending(s: Session) -> list[str]:
    return list(
        s.scalars(
            select(Job.id)
            .where(Job.kind == "evaluation.run", Job.status.in_(("queued", "running")))
            .order_by(Job.created_at, Job.id)
        )
    )


def _finish(s: Session, job: Job, ev: EvaluationRow) -> None:
    report = evaluations.summary(s, ev)
    ev.results, ev.ended_at = report["metrics"], jobs.now()
    job.ended_at = jobs.now()
    job.status = (
        "failed" if job.failed_items >= max(job.progress_total, 1) else ("partial" if job.failed_items else "succeeded")
    )
    s.add(JobEvent(job_id=job.id, project_id=job.project_id, type="status", message=job.status))


def advance(db: Database, files: FileStore, jid: str) -> dict[str, Any]:
    # Postgres row lock is held through the case/result/next checkpoint commit.
    # Another invocation waits or observes the committed result; no duplicate case.
    with db.session() as s:
        job = s.scalar(select(Job).where(Job.id == jid).with_for_update(skip_locked=True))
        if job is None:
            return {"job_id": jid, "status": "busy_or_missing"}
        if job.status in jobs.TERMINAL:
            return {"job_id": jid, "status": job.status}
        if job.kind != "evaluation.run":
            raise DomainError("REMOTE_LOCAL_REQUIRED", "로컬 작업을 .rsproj로 가져오세요", status_code=409)
        ev = s.get(EvaluationRow, job.params.get("evaluation_id"))
        if ev is None or ev.project_id != job.project_id or ev.job_id != job.id:
            raise DomainError("JOB_RETRY_SUPERSEDED", "현재 평가의 작업만 실행할 수 있어요", status_code=409)
        # Remote execution currently supports deterministic retrieval only; do not retry paid calls after a crash.
        if ev.mode != "retrieve" or any(m in evaluations.JUDGE_METRICS for m in ev.metrics):
            job.status, job.ended_at = "failed", jobs.now()
            job.error = {
                "code": "REMOTE_LOCAL_REQUIRED",
                "message": "원격에서는 검색 평가만 지원해요",
                "retryable": False,
                "stage": "evaluation",
            }
            return {"job_id": jid, "status": job.status}
        existing = list(s.scalars(select(CaseResultRow).where(CaseResultRow.evaluation_id == ev.id)))
        done = {r.case_id for r in existing}
        job.progress_total, job.progress_done = len(ev.case_ids), len(done)
        job.failed_items = sum(int(r.failed) for r in existing)
        if job.cancel_requested:
            report = evaluations.summary(s, ev)
            ev.results, ev.ended_at = report["metrics"], jobs.now()
            job.status, job.ended_at = "cancelled", jobs.now()
            s.add(JobEvent(job_id=job.id, project_id=job.project_id, type="status", message="cancelled"))
            return {"job_id": jid, "status": job.status}
        job.status = "running"
        ev.ended_at = None
        job.started_at = job.started_at or jobs.now()
        job.heartbeat_at = jobs.now()
        remaining = [cid for cid in ev.case_ids if cid not in done]
        if not remaining:
            _finish(s, job, ev)
            return {"job_id": jid, "status": job.status, "done": len(done), "total": job.progress_total}
        case = s.get(EvalCaseRow, remaining[0])
        try:
            evaluations.verify_case_input(ev, case)
        except DomainError as exc:
            ev.ended_at = jobs.now()
            job.status, job.ended_at = ("partial" if done else "failed"), jobs.now()
            job.error = {"code": exc.code, "message": exc.message, "retryable": False, "stage": "evaluation"}
            s.add(JobEvent(job_id=job.id, project_id=job.project_id, type="status", message=job.status))
            return {"job_id": jid, "status": job.status}
        assert case is not None
        result = evaluations.run_case(s, files, ev, case, False)
        s.flush()
        done.add(case.id)
        job.progress_done, job.heartbeat_at = len(done), jobs.now()
        job.failed_items += int(result.failed)
        checkpoint = JobCheckpointRow(
            job_id=job.id,
            project_id=job.project_id,
            seq=len(done),
            cursor=remaining[1] if len(remaining) > 1 else None,
            done_keys=[cid for cid in ev.case_ids if cid in done],
        )
        s.merge(checkpoint)
        s.add(
            JobEvent(
                job_id=job.id,
                project_id=job.project_id,
                type="progress",
                message=f"{len(done)} / {len(ev.case_ids)}",
                data={"done": len(done), "total": len(ev.case_ids)},
            )
        )
        if len(done) == len(ev.case_ids):
            _finish(s, job, ev)
        return {"job_id": jid, "status": job.status, "done": len(done), "total": len(ev.case_ids)}
