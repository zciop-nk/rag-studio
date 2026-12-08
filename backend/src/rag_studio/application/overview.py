"""P01 프로젝트 홈 개요: 다음 할 일 · 마지막 평가 이후 변화(같은 조건일 때만 수치) · 진행 단계 · 구성 · 최근 기록.

모든 수치는 실행 기록에서 계산한다(가짜 수치 금지). 비교 문장은 같은 평가셋·split·스냅샷·k·지표 정의인
두 평가(끝난 것)가 있을 때만 만들고, 아니면 '비교할 수 있는 평가가 아직 없어요'.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..domain.projects import ChangeSummary, NextAction, Overview, RecentJob, StageStatus
from ..storage.models_data import (
    CaseResultRow,
    Dataset,
    EvalCaseRow,
    EvaluationRow,
    ExportRow,
    Job,
    PipelineVersion,
    Snapshot,
)
from . import evaluations, pipelines
from .projects import get_project, source_count, to_out

CHANGE_METRIC = "recall"


def _version_label(s: Session, vid: str | None) -> str:
    v = s.get(PipelineVersion, vid) if vid else None
    return f"v{v.seq}" if v else (vid or "—")


def _finished_evals(s: Session, pid: str) -> list[EvaluationRow]:
    return list(
        s.scalars(
            select(EvaluationRow)
            .where(EvaluationRow.project_id == pid, EvaluationRow.ended_at.is_not(None))
            .order_by(EvaluationRow.ended_at.desc(), EvaluationRow.id.desc())
        )
    )


def change_summary(s: Session, pid: str) -> ChangeSummary:
    evs = _finished_evals(s, pid)
    if not evs:
        return ChangeSummary(comparable=False, sentence="기준 평가를 실행하면 이후 변화를 여기서 보여줘요")
    last = evs[0]
    prev = next(
        (
            e
            for e in evs[1:]
            if evaluations.comparison_key(e) == evaluations.comparison_key(last)
            and len(evaluations.results_of(s, e.id)) == len(e.case_ids)
        ),
        None,
    )
    if len(evaluations.results_of(s, last.id)) != len(last.case_ids):
        prev = None
    if prev is None:
        return ChangeSummary(
            comparable=False,
            sentence="비교할 수 있는 평가가 아직 없어요 — 같은 평가셋·스냅샷·k로 한 번 더 평가하면 변화를 보여줘요",
            evaluation_ids=[last.id],
        )
    a = evaluations.summary(s, prev)["metrics"].get(CHANGE_METRIC)
    b = evaluations.summary(s, last)["metrics"].get(CHANGE_METRIC)
    if not a or not b or a["value"] is None or b["value"] is None:
        return ChangeSummary(
            comparable=False,
            sentence="두 평가 모두 Recall을 계산할 문항이 없어 변화를 말할 수 없어요",
            evaluation_ids=[prev.id, last.id],
        )
    d = get_dataset_version(s, last.dataset_id)
    delta = b["value"] - a["value"]
    move = (
        f"{a['value']:.2f}으로 같아요"
        if delta == 0
        else f"{a['value']:.2f} → {b['value']:.2f}({delta:+.2f})로 {'올랐어요' if delta > 0 else '내려갔어요'}"
    )
    den = (
        f"분모 {b['eligible']}"
        if a["eligible"] == b["eligible"]
        else f"분모 {a['eligible']} → {b['eligible']}(평가셋 문항이 달라졌어요)"
    )
    sentence = (
        f"마지막 평가({_version_label(s, last.target)})의 Recall@{last.k}는 "
        f"이전 평가({_version_label(s, prev.target)})보다 "
        f"{move} · 같은 평가셋 v{d}·split {last.split or '전체'}·"
        f"스냅샷·지표 정의 v{last.metric_def_version} · {den}"
    )
    return ChangeSummary(
        comparable=True,
        sentence=sentence,
        metric=f"recall@{last.k}",
        before=a["value"],
        after=b["value"],
        eligible_before=a["eligible"],
        eligible_after=b["eligible"],
        evaluation_ids=[prev.id, last.id],
        conditions={
            "dataset_id": last.dataset_id,
            "split": last.split,
            "snapshot_id": last.snapshot_id,
            "k": last.k,
            "metric_def_version": last.metric_def_version,
        },
    )


def get_dataset_version(s: Session, did: str) -> int | None:
    d = s.get(Dataset, did)
    return d.version if d else None


def overview(s: Session, pid: str) -> Overview:
    p = get_project(s, pid)
    base = f"/projects/{pid}"
    n_src = source_count(s, pid)
    has_snap = s.scalar(select(func.count()).select_from(Snapshot).where(Snapshot.project_id == pid)) or 0
    pl = pipelines.get_pipeline(s, pid)
    active = s.get(PipelineVersion, pl.active_version_id) if pl.active_version_id else None
    ds_rows = list(s.scalars(select(Dataset).where(Dataset.project_id == pid).order_by(Dataset.created_at.desc())))
    counts = {
        d.id: dict(
            s.execute(
                select(EvalCaseRow.review_status, func.count())
                .where(EvalCaseRow.dataset_id == d.id)
                .group_by(EvalCaseRow.review_status)
            ).all()
        )
        for d in ds_rows
    }
    editable = next((d for d in ds_rows if not d.frozen), ds_rows[0] if ds_rows else None)
    reviewed = max((c.get("reviewed", 0) for c in counts.values()), default=0)
    draft = counts.get(editable.id, {}).get("draft", 0) if editable else 0
    total_cases = sum(counts.get(editable.id, {}).values()) if editable else 0
    best_ds = max(ds_rows, key=lambda d: counts[d.id].get("reviewed", 0), default=None)
    evs = _finished_evals(s, pid)
    last = evs[0] if evs else None
    last_fail = None
    if last:
        fails = [
            r
            for r in s.scalars(
                select(CaseResultRow).where(CaseResultRow.evaluation_id == last.id).order_by(CaseResultRow.seq)
            )
            if r.confirmed_cause or r.cause
        ]
        last_fail = (len(fails), fails[0].id) if fails else None

    if n_src == 0:
        nxt = NextAction(
            kind="add_sources",
            label="자료 추가하기",
            reason="아직 자료가 없어요 — 문서를 넣어야 구성을 시작할 수 있어요",
            href=f"{base}/sources",
        )
    elif not has_snap:
        nxt = NextAction(
            kind="create_snapshot",
            label="스냅샷 만들기",
            reason=f"자료 {n_src}개가 있어요 — 색인·평가의 기준이 될 스냅샷을 만드세요",
            href=f"{base}/sources",
        )
    elif active is None:
        nxt = NextAction(
            kind="configure_pipeline",
            label="파이프라인 구성하기",
            reason="활성 구성 버전이 없어요 — Builder에서 색인을 만들고 버전을 저장·적용하세요",
            href=f"{base}/builder",
        )
    elif not ds_rows or total_cases == 0 and reviewed == 0:
        nxt = NextAction(
            kind="create_dataset",
            label="평가셋 만들기",
            reason="평가 질문이 없어요 — 질문을 만들고 정답 근거를 지정하세요",
            href=f"{base}/datasets",
        )
    elif reviewed == 0:
        nxt = NextAction(
            kind="review_cases",
            label=f"미검수 {draft}개 열기",
            reason="검수를 마친 질문만 기준 평가에 들어가요",
            href=f"{base}/datasets?ds={editable.id if editable else ''}",
        )
    elif last is None:
        nxt = NextAction(
            kind="run_evaluation",
            label=f"지금 {reviewed}문항으로 평가",
            reason="검수한 질문으로 첫 기준 평가를 실행하세요",
            href=f"{base}/evaluations?new=1&ds={best_ds.id if best_ds else ''}",
        )
    elif last_fail:
        nxt = NextAction(
            kind="view_failures",
            label=f"실패 {last_fail[0]}건 보기",
            reason="마지막 평가의 실패 원인을 확인하고 개선 실험을 고르세요",
            href=f"{base}/evaluations/{last.id}/cases/{last_fail[1]}",
        )
    else:
        nxt = NextAction(
            kind="open_playground",
            label="Playground 열기",
            reason="마지막 평가에 분류된 실패가 없어요 — 실제 질문으로 확인해 보세요",
            href=f"{base}/playground",
        )

    last_sum = evaluations.summary(s, last) if last else None
    export_status = list(s.scalars(select(ExportRow.status).where(ExportRow.project_id == pid)))
    verified_export = "verified" in export_status
    any_export = bool(export_status)
    stages = [
        StageStatus(
            key="sources",
            label="자료",
            status="done" if n_src else "todo",
            detail=f"{n_src}개" if n_src else "아직 없음",
        ),
        StageStatus(
            key="pipeline",
            label="구성",
            status="done" if active else "todo",
            detail=f"v{active.seq} 활성" if active else "활성 버전 없음",
        ),
        StageStatus(
            key="dataset",
            label="평가셋",
            status="done" if reviewed else "todo",
            detail=f"검수 {reviewed}문항" if reviewed else ("미검수만 있음" if ds_rows else "아직 없음"),
        ),
        StageStatus(
            key="evaluation",
            label="평가",
            status="done" if last else "todo",
            detail=f"최근 {last_sum['executed']}/{last_sum['total']}문항" if last_sum else "아직 없음",
        ),
        StageStatus(
            key="export",
            label="내보내기",
            status="done" if verified_export else "todo",
            detail="검증된 패키지 있음" if verified_export else ("검증 전" if any_export else "아직 없음"),
        ),
    ]
    jobs = s.scalars(select(Job).where(Job.project_id == pid).order_by(Job.created_at.desc()).limit(5))
    ch = change_summary(s, pid)
    return Overview(
        project=to_out(p),
        next_action=nxt,
        change_summary=ch.sentence,
        change=ch,
        stages=stages,
        source_count=n_src,
        active_version={"id": active.id, "seq": active.seq, "note": active.note, "config_hash": active.config_hash}
        if active
        else None,
        recent_jobs=[RecentJob(id=j.id, kind=j.kind, status=j.status, created_at=j.created_at) for j in jobs],
    )
