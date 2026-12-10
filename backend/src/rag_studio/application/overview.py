"""P01 프로젝트 홈 개요: 다음 할 일 · 마지막 평가 이후 변화(같은 조건일 때만 수치) · 진행 단계 · 구성 · 최근 기록.

모든 수치는 실행 기록에서 계산한다(가짜 수치 금지). 비교 문장은 같은 평가셋·split·스냅샷·k·지표 정의인
두 평가(끝난 것)가 있을 때만 만들고, 아니면 '비교할 수 있는 평가가 아직 없어요'.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..domain.projects import ChangeSummary, NextAction, Overview, ReadinessCheck, RecentJob, StageStatus
from ..errors import DomainError
from ..storage.models_data import (
    CaseResultRow,
    Dataset,
    Document,
    DocumentRevision,
    EvalCaseRow,
    EvaluationRow,
    ExportRow,
    Job,
    PipelineVersion,
    RunRow,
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
    snapshot = None
    index = None
    if active is not None:
        try:
            spec = pipelines.parse_spec(active.spec)
            snapshot = pipelines.resolve_snapshot(s, pid, spec, None)
            index = pipelines.find_index(s, pid, snapshot.id, active.offline_hash)
        except DomainError:
            pass
    last = next(
        (
            e
            for e in evs
            if active
            and snapshot
            and e.target == active.id
            and e.snapshot_id == snapshot.id
            and e.config_hash == active.config_hash
        ),
        None,
    )
    source_revs = list(
        s.scalars(
            select(DocumentRevision)
            .join(Document, Document.current_revision_id == DocumentRevision.id)
            .where(Document.project_id == pid, Document.deleted_at.is_(None))
        )
    )
    parsed = sum(r.parse_status == "parsed" for r in source_revs)
    pending = sum(r.parse_status == "pending" for r in source_revs)
    failed = len(source_revs) - parsed - pending
    current_ids = {r.id for r in source_revs if r.parse_status == "parsed"}
    snapshot_current = bool(
        snapshot and current_ids and not pending and not failed and current_ids == set(snapshot.revision_ids)
    )
    last_fail = None
    if last:
        fails = [
            r
            for r in s.scalars(
                select(CaseResultRow).where(CaseResultRow.evaluation_id == last.id).order_by(CaseResultRow.seq)
            )
            if r.confirmed_cause or r.cause or r.failed or r.answer_status == "error"
        ]
        last_fail = (len(fails), fails[0].id) if fails else None

    active_sum = evaluations.summary(s, last) if last else None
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
    elif pending or failed:
        nxt = NextAction(
            kind="review_sources",
            label="자료 처리 상태 확인",
            reason="아직 읽지 못했거나 처리 중인 자료가 있어요.",
            href=f"{base}/sources",
        )
    elif not snapshot_current:
        nxt = NextAction(
            kind="refresh_snapshot",
            label="현재 자료 반영하기",
            reason="현재 활성 구성의 스냅샷과 자료가 달라요. 스냅샷을 확인하세요.",
            href=f"{base}/sources",
        )
    elif snapshot is None or index is None:
        nxt = NextAction(
            kind="prepare_active_index",
            label="현재 색인 확인하기",
            reason="활성 버전의 검색 자료 또는 색인이 준비되지 않았어요.",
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
    elif last is not None and active_sum and active_sum["partial"]:
        nxt = NextAction(
            kind="review_partial",
            label="미완료 평가 확인",
            reason="현재 버전 평가가 일부만 실행됐어요. 실행 결과와 실패 원인을 확인하세요.",
            href=f"{base}/evaluations/{last.id}",
        )
    elif last is not None and last_fail:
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

    last_sum = active_sum
    exports = list(s.scalars(select(ExportRow).where(ExportRow.project_id == pid)))
    verified_export = any(
        x.status == "verified"
        and active
        and snapshot
        and index
        and x.version_id == active.id
        and x.snapshot_id == snapshot.id
        and x.index_id == index.id
        for x in exports
    )
    any_export = bool(exports)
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
            status="done" if last_sum and not last_sum["partial"] and last_sum["total"] > 0 else "todo",
            detail=f"최근 {last_sum['executed']}/{last_sum['total']}문항" if last_sum else "아직 없음",
        ),
        StageStatus(
            key="export",
            label="내보내기",
            status="done" if verified_export else "todo",
            detail="검증된 패키지 있음" if verified_export else ("미검증" if any_export else "아직 없음"),
        ),
    ]
    tested = False
    if active and snapshot and snapshot_current and index:
        runs = s.scalars(
            select(RunRow)
            .where(
                RunRow.project_id == pid,
                RunRow.target == active.id,
                RunRow.config_hash == active.config_hash,
                RunRow.kind == "query",
                RunRow.status == "succeeded",
            )
            .order_by(RunRow.created_at.desc())
            .limit(200)
        )
        tested = any(
            r.payload.get("snapshot_id") == snapshot.id and r.payload.get("index_id") == index.id for r in runs
        )
    full_eval = bool(last_sum and not last_sum["partial"] and last_sum["total"] > 0)
    measured = bool(
        snapshot_current
        and index
        and full_eval
        and last_sum
        and any(m.get("value") is not None and m.get("scored", 0) > 0 for m in last_sum["metrics"].values())
    )
    readiness = [
        ReadinessCheck(
            key="ingest",
            label="자료 처리",
            status="done" if parsed and not pending and not failed else "todo",
            detail=f"읽음 {parsed} · 처리 중 {pending} · 확인 필요 {failed}",
            href=f"{base}/sources",
        ),
        ReadinessCheck(
            key="snapshot",
            label="현재 자료 반영",
            status="done" if snapshot_current else "todo",
            detail=f"스냅샷 {snapshot.seq}" if snapshot_current and snapshot else "자료 변경 또는 스냅샷 확인 필요",
            href=f"{base}/sources",
        ),
        ReadinessCheck(
            key="index",
            label="현재 구성 실행 준비",
            status="done" if index and snapshot_current else "todo",
            detail="색인 준비 완료" if index and snapshot_current else "현재 자료 색인 미확인",
            href=f"{base}/builder",
        ),
        ReadinessCheck(
            key="question",
            label="첫 실제 질문",
            status="done" if tested else "todo",
            detail="현재 구성·색인 실행 기록 있음" if tested else "현재 구성으로 질문해 보세요",
            href=f"{base}/playground",
        ),
        ReadinessCheck(
            key="quality",
            label="현재 구성 평가",
            status="done" if measured else "todo",
            detail="측정 기록 있음 · 품질 통과와는 별개" if measured else "완료된 유효 평가 필요",
            href=f"{base}/evaluations/{last.id}" if last else f"{base}/evaluations",
        ),
        ReadinessCheck(
            key="improve",
            label="실패 확인 및 개선",
            status="todo" if last_fail or not measured else "done",
            detail=(
                f"실패·확인 필요 {last_fail[0]}건" if last_fail else "분류된 실패 없음" if measured else "평가 후 확인"
            ),
            href=f"{base}/evaluations/{last.id}/cases/{last_fail[1]}" if last and last_fail else f"{base}/experiments",
        ),
        ReadinessCheck(
            key="release",
            label="검색 패키지 검증",
            status="done" if verified_export and snapshot_current else "todo",
            detail="현재 구성 검색 동등성 검증" if verified_export and snapshot_current else "현재 자료 내보내기 미검증",
            href=f"{base}/export",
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
        readiness=readiness,
        source_count=n_src,
        active_version={"id": active.id, "seq": active.seq, "note": active.note, "config_hash": active.config_hash}
        if active
        else None,
        recent_jobs=[RecentJob(id=j.id, kind=j.kind, status=j.status, created_at=j.created_at) for j in jobs],
    )
