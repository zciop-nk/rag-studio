// P15 실험 비교: ① 고정/변경 조건 한 줄 ② 구성별 결과(분모·실패) ③ 문항 단위 개선/악화 ④ 품질-지연 Pareto ⑤ 적용(승인)
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { HelpButton } from "../features/learning/Learning";
import { api, errorMessage, type JobInfo, type ExperimentCandidate, type ExperimentCompare, type ExperimentSummary, type PipelineVersionInfo } from "../api/client";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Notice, SelectField, Spinner, type Tone } from "../components/ui";
import { METRIC_LABEL } from "./EvaluationsPage";
import { denominators, metricValue } from "./EvalReportPage";

const TERMINAL = new Set(["succeeded", "failed", "partial", "cancelled", "interrupted"]);
const STATUS: Record<string, { tone: Tone; label: string }> = {
  queued: { tone: "progress", label: "대기" },
  running: { tone: "progress", label: "실행 중" },
  succeeded: { tone: "ok", label: "완료" },
  partial: { tone: "warn", label: "일부 실패" },
  failed: { tone: "err", label: "실패" },
  cancelled: { tone: "neutral", label: "취소" },
  interrupted: { tone: "warn", label: "중단됨" },
  unknown: { tone: "neutral", label: "—" },
};

function signed(x: number, digits = 3) {
  return `${x >= 0 ? "+" : ""}${x.toFixed(digits)}`;
}

export function ExperimentPage() {
  const { pid = "", xid = "" } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [search] = useSearchParams();
  const preparationId = search.get("prepare");
  const preparation = useQuery({ queryKey: ["learning-preparation", pid, xid, preparationId], enabled: !!preparationId, queryFn: async () => { const j = await api.get<JobInfo>(`/jobs/${preparationId}`); if (j.project_id !== pid || j.kind !== "learning.compare" || j.params.experiment_id !== xid) throw new Error("이 실험의 준비 작업이 아니에요."); return j; }, refetchInterval: (q) => q.state.error || q.state.data && TERMINAL.has(q.state.data.status) ? false : 1000 });
  const exp = useQuery({
    queryKey: ["experiment", pid, xid],
    queryFn: () => api.get<ExperimentSummary>(`/projects/${pid}/experiments/${xid}`),
    refetchInterval: (q) => (preparationId && !preparation.isError && (!preparation.data || !TERMINAL.has(preparation.data.status) || (preparation.data.status === "succeeded" && (q.state.data?.candidates.length ?? 0) < 3)) || q.state.data?.candidates.some((c) => !TERMINAL.has(c.status)) ? 1500 : false),
  });
  const versions = useQuery({ queryKey: ["versions", pid], queryFn: () => api.get<PipelineVersionInfo[]>(`/projects/${pid}/pipelines/default/versions`) });
  const [newVersion, setNewVersion] = useState<string | null>(null);
  const [aId, setA] = useState<string | null>(null);
  const [bId, setB] = useState<string | null>(null);
  const [metric, setMetric] = useState<string | null>(null);
  const [asked, setAsked] = useState(false);
  const [applyTarget, setApplyTarget] = useState<ExperimentCandidate | null>(null);
  const [restore, setRestore] = useState<{ previous: string | null; applied: string } | null>(null);

  const refresh = () => qc.invalidateQueries({ queryKey: ["experiment", pid, xid] });
  const onErr = (e: unknown) => toast({ tone: "err", message: errorMessage(e) });
  const add = useMutation({
    mutationFn: (version_id: string) => api.post(`/projects/${pid}/experiments/${xid}/candidates`, { version_id }),
    onSuccess: () => {
      setNewVersion(null);
      refresh();
    },
  });
  const rerun = useMutation({
    mutationFn: (cid: string) => api.post(`/projects/${pid}/experiments/${xid}/candidates/${cid}:rerun`, {}),
    onSuccess: refresh,
    onError: onErr,
  });
  const apply = useMutation({
    mutationFn: (c: ExperimentCandidate) =>
      api.post<{ active_version_id: string; previous_version_id: string | null }>(`/projects/${pid}/experiments/${xid}/candidates/${c.id}:activate`, { confirm: true }),
    onSuccess: (r) => {
      setApplyTarget(null);
      setRestore({ previous: r.previous_version_id, applied: r.active_version_id });
      refresh();
      qc.invalidateQueries({ queryKey: ["versions", pid] });
    },
    onError: onErr,
  });
  const undo = useMutation({
    mutationFn: (vid: string) => api.post(`/projects/${pid}/pipelines/default/versions/${vid}:activate`),
    onSuccess: () => {
      setRestore(null);
      refresh();
      qc.invalidateQueries({ queryKey: ["versions", pid] });
      toast({ tone: "ok", message: "이전 활성 버전으로 되돌렸어요" });
    },
    onError: onErr,
  });

  const e = exp.data;
  const cands = e?.candidates ?? [];
  const done = cands.filter((c) => (c.status === "succeeded" || c.status === "partial") && c.total > 0 && c.executed === c.total);
  const a = aId ?? done[0]?.id ?? "";
  const b = bId ?? done[1]?.id ?? "";
  const m = metric ?? e?.primary_metric ?? "ndcg";
  const cmp = useQuery({
    queryKey: ["exp-compare", pid, xid, a, b, m],
    enabled: asked && !!a && !!b && a !== b,
    queryFn: () => api.get<ExperimentCompare>(`/projects/${pid}/experiments/${xid}/compare?a=${a}&b=${b}&metric=${m}`),
  });

  if (exp.isLoading) return <div className="page"><Spinner /></div>;
  if (exp.isError || !e) return <div className="page"><Notice tone="err">{errorMessage(exp.error)}</Notice></div>;
  const f = e.fixed;
  const used = new Set(cands.map((c) => c.version_id));
  const vLabel = (id: string | null) => {
    const v = versions.data?.find((x) => x.id === id);
    return v ? `v${v.seq}` : "—";
  };
  const points = done
    .filter((c) => c.metrics[e.primary_metric]?.value !== null && c.metrics[e.primary_metric] && c.latency_ms.p50 !== null)
    .map((c) => ({ label: c.label, x: Math.round(c.latency_ms.p50 ?? 0), y: c.metrics[e.primary_metric].value as number, pareto: e.pareto.includes(c.label) }));

  return (
    <div className="page page--wide">
      {preparationId && preparation.isError && <Notice tone="err">{errorMessage(preparation.error)}</Notice>}
      {preparationId && preparation.data && preparation.data.status !== "succeeded" && <Notice tone={TERMINAL.has(preparation.data.status) ? "err" : "progress"}>{TERMINAL.has(preparation.data.status) ? `비교 준비 실패: ${preparation.data.error?.message ?? preparation.data.status}` : "색인을 준비하고 비교 평가를 접수하는 중이에요."} <Link to={`/projects/${pid}/jobs`}>실행 이력</Link></Notice>}
      <p className="muted">
        <Link to={`/projects/${pid}/experiments`}>실험</Link> / {e.name}
      </p>
      <header className="page__head">
        <div>
          <h1 className="page__title">{e.name}</h1>
          <p className="cond-bar" aria-label="고정 조건">
            <strong>고정</strong> 평가셋 v{f.dataset_version} · split {f.split ?? "전체"} · {f.chunking_snapshots?.length ? `동일 원문 청킹 ${f.chunking_snapshots.length}개 스냅샷 비교 · 기준` : "스냅샷"} <span className="mono">{f.snapshot_id}</span> · {f.mode === "answer" ? "답변까지" : "검색만"} · k={f.k} · 지표 정의 v{f.metric_def_version} · seed {f.seed} · 문항당 {f.limits.timeout_s}초
            <span className="muted"> / 변경: 구성 버전</span>
          </p>
        </div>
      </header>

      {e.acceptance && <Notice tone="neutral">적용 기준: {METRIC_LABEL[e.primary_metric] ?? e.primary_metric} ≥ {e.acceptance.min_quality} · 하락 문항 ≤ {e.acceptance.max_regression_ratio * 100}% · p95 ≤ {e.acceptance.max_p95_ms}ms. 최초 후보 A 평가를 기준으로 고정했어요.</Notice>}
      {e.approval && <Notice tone={e.approval.settled_est + e.approval.reserved_est >= e.approval.max_total ? "err" : "progress"}>실험 승인 한도 {e.approval.max_total.toLocaleString()}원 · 정산 추정 {e.approval.settled_est.toFixed(2)}원 · 예약 추정 {e.approval.reserved_est.toFixed(2)}원. 실제 제공자 청구액과 다를 수 있어요.</Notice>}
      {e.approval_locked && <p className="muted">승인된 자동 실험 후보만 실행합니다. 후보를 변경하거나 다시 실행하려면 새 개선 계획을 승인하세요.</p>}
      {restore && (
        <Notice tone="ok">
          {vLabel(restore.applied)}을 활성 버전으로 적용했어요.{" "}
          {restore.previous && (
            <Button size="sm" onClick={() => undo.mutate(restore.previous!)} disabled={undo.isPending}>
              이전 버전 {vLabel(restore.previous)}로 되돌리기
            </Button>
          )}
        </Notice>
      )}

      <div className="report">
        <div className="report__main">
          <Card
            title="후보별 결과"
            actions={
              <div className="row">
                <SelectField
                  id="cand-version"
                  label="후보로 추가할 버전"
                  value={newVersion ?? ""}
                  onChange={(ev) => setNewVersion(ev.target.value || null)}
                  options={[
                    { value: "", label: "버전 고르기" },
                    ...(versions.data ?? []).filter((v) => !used.has(v.id)).map((v) => ({ value: v.id, label: `v${v.seq}${v.active ? " (활성)" : ""}${v.note ? ` · ${v.note}` : ""}` })),
                  ]}
                />
                <Button variant="primary" disabled={e.approval_locked || !newVersion || add.isPending} onClick={() => add.mutate(newVersion!)}>
                  후보 추가
                </Button>
              </div>
            }
          >
            {add.isError && <Notice tone="err">{errorMessage(add.error)}</Notice>}
            {cands.length === 0 ? (
              <EmptyState title="아직 후보가 없어요" body="비교할 구성 버전을 2개 이상 추가하세요. 추가하면 고정 조건으로 바로 평가해요." />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>후보</th>
                    <th>버전</th>
                    <th>상태</th>
                    <th>
                      {METRIC_LABEL[e.primary_metric] ?? e.primary_metric}@{f.k}
                    </th>
                    <th>Recall@{f.k}</th>
                    <th>지연 p50</th>
                    <th>실패</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {cands.map((c) => {
                    const st = STATUS[c.status] ?? STATUS.unknown;
                    const prim = c.metrics[e.primary_metric];
                    const ready = TERMINAL.has(c.status);
                    const complete = (c.status === "succeeded" || c.status === "partial") && c.total > 0 && c.executed === c.total;
                    return (
                      <tr key={c.id}>
                        <td>
                          <strong>{c.label}</strong> {e.pareto.includes(c.label) && <Badge tone="ok">Pareto</Badge>}
                        </td>
                        <td>
                          v{c.version_seq ?? "?"} {c.version_id === e.active_version_id && <Badge tone="progress">활성</Badge>}
                          {f.chunking_snapshots?.length && c.snapshot_id && <div className="muted mono">{c.snapshot_id}</div>}
                          {c.runs > 1 && <span className="muted"> · 실행 {c.runs}회</span>}
                        </td>
                        <td>
                          <Badge tone={st.tone}>{st.label}</Badge>
                          {!complete && <span className="muted"> {c.executed}/{c.total}</span>}
                          {c.error && <div className="muted">{c.error.message}</div>}
                          {c.acceptance && <><div><Badge tone={c.acceptance.passed?"ok":"warn"}>{c.acceptance.passed?"목표 충족":"적용 보류"}</Badge></div>{!c.acceptance.passed && <div className="muted">{c.acceptance.reasons.join(" · ")}</div>}{c.acceptance.paired !== undefined && <div className="muted">하락 {c.acceptance.worsened}/{c.acceptance.paired}문항</div>}</>}
                        </td>
                        <td>
                          {ready ? metricValue(prim) : "—"}
                          {ready && prim && <div className="muted">{denominators(prim)}</div>}
                        </td>
                        <td>{ready ? metricValue(c.metrics.recall) : "—"}</td>
                        <td>{c.latency_ms.p50 === null ? "—" : `${Math.round(c.latency_ms.p50)}ms`}</td>
                        <td>{ready ? c.failures : "—"}</td>
                        <td className="table__actions">
                          <Link to={`/projects/${pid}/evaluations/${c.evaluation_id}`}>리포트</Link>
                          <Button size="sm" variant="ghost" disabled={e.approval_locked || !ready || rerun.isPending} onClick={() => rerun.mutate(c.id)}>
                            다시 실행
                          </Button>
                          <Button size="sm" disabled={!complete || c.version_id === e.active_version_id || c.acceptance?.passed === false} onClick={() => setApplyTarget(c)}>
                            적용…
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            <p className="field__hint">일반 실험은 동일 스냅샷, 청킹 실험은 승인된 동일 원문 스냅샷만 비교해요. 실패한 후보도 행은 남고 점수는 ‘—’로 보여요.</p>
          </Card>

          <Card title="차이 검정 · 문항 단위">
            {done.length < 2 ? (
              <p className="muted">끝난 후보가 2개 이상이면 비교할 수 있어요.</p>
            ) : (
              <>
                <div className="row wrap">
                  <SelectField id="cmp-a" label="A" value={a} onChange={(ev) => setA(ev.target.value)} options={done.map((c) => ({ value: c.id, label: `${c.label} · v${c.version_seq}` }))} />
                  <SelectField id="cmp-b" label="B" value={b} onChange={(ev) => setB(ev.target.value)} options={done.map((c) => ({ value: c.id, label: `${c.label} · v${c.version_seq}` }))} />
                  <SelectField id="cmp-metric" label="지표" value={m} onChange={(ev) => setMetric(ev.target.value)} options={f.metrics.map((x) => ({ value: x, label: METRIC_LABEL[x] ?? x }))} />
                  <HelpButton term={`metric.${m}`} label={METRIC_LABEL[m] ?? m} />
                  <Button variant="primary" disabled={a === b} onClick={() => setAsked(true)}>
                    차이 검정
                  </Button>
                </div>
                {a === b && <p className="muted">서로 다른 두 후보를 고르세요.</p>}
                {cmp.isError && <Notice tone="err">{errorMessage(cmp.error)}</Notice>}
                {cmp.data && (
                  <div className="cmp">
                    <p className="report__lead">
                      {cmp.data.b.label} − {cmp.data.a.label} = {signed(cmp.data.diff)} (95% 구간 [{signed(cmp.data.ci95[0])}, {signed(cmp.data.ci95[1])}]) · p={cmp.data.p_value.toFixed(3)} · {cmp.data.n}문항
                    </p>
                    <p>
                      <Badge tone={cmp.data.significant ? "ok" : "neutral"}>{cmp.data.verdict}</Badge>{" "}
                      <span className="muted">
                        개선 {cmp.data.counts.improved} · 악화 {cmp.data.counts.worsened} · 같음 {cmp.data.counts.same} · 쌍 부트스트랩 {cmp.data.resamples.toLocaleString("ko-KR")}회(seed {cmp.data.seed})
                      </span>
                    </p>
                    {cmp.data.small_sample && <Notice tone="warn">비교 문항이 {cmp.data.n}개로 적어요(30개 미만). 구간이 넓어 작은 차이는 확인하기 어려워요.</Notice>}
                    {cmp.data.only_in_one > 0 && <p className="muted">한쪽에서만 평가된 문항 {cmp.data.only_in_one}개는 비교에서 뺐어요.</p>}
                    {cmp.data.counts.improved + cmp.data.counts.worsened === 0 ? (
                      <p className="muted">점수가 달라진 문항이 없어요.</p>
                    ) : (
                    <table className="table">
                      <thead>
                        <tr>
                          <th>문항</th>
                          <th>{cmp.data.a.label}</th>
                          <th>{cmp.data.b.label}</th>
                          <th>변화</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cmp.data.cases
                          .filter((x) => x.change !== "same")
                          .map((x) => (
                            <tr key={x.case_id}>
                              <td>
                                <span className="mono">Q-{String(x.seq ?? 0).padStart(3, "0")}</span> {x.question}
                              </td>
                              <td>{x.a.toFixed(2)}</td>
                              <td>{x.b.toFixed(2)}</td>
                              <td>{x.change === "improved" ? <Badge tone="ok">개선</Badge> : <Badge tone="err">악화</Badge>}</td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                    )}
                  </div>
                )}
              </>
            )}
          </Card>
        </div>

        <aside className="report__side">
          <Card title={`품질-지연 Pareto (${METRIC_LABEL[e.primary_metric] ?? e.primary_metric} · p50)`}>
            {points.length === 0 ? (
              <p className="muted">끝난 후보가 없어요.</p>
            ) : (
              <figure className="chart" aria-label="품질-지연 산점도">
                <ResponsiveContainer width="100%" height={240}>
                  <ScatterChart margin={{ top: 16, right: 16, bottom: 8, left: 0 }}>
                    <CartesianGrid stroke="var(--color-line)" />
                    <XAxis type="number" dataKey="x" name="지연 p50(ms)" unit="ms" stroke="var(--color-ink-3)" />
                    <YAxis type="number" dataKey="y" name={e.primary_metric} domain={[0, 1]} stroke="var(--color-ink-3)" />
                    <Tooltip cursor={false} />
                    <Scatter data={points.filter((p) => p.pareto)} fill="var(--color-accent)">
                      <LabelList dataKey="label" position="top" />
                    </Scatter>
                    <Scatter data={points.filter((p) => !p.pareto)} fill="var(--color-ink-3)">
                      <LabelList dataKey="label" position="top" />
                    </Scatter>
                  </ScatterChart>
                </ResponsiveContainer>
                <figcaption className="field__hint">
                  {points.map((p) => `${p.label}: ${p.y.toFixed(2)} · ${p.x}ms${p.pareto ? " (Pareto)" : ""}`).join(" / ")}. 다른 후보보다 품질과 속도 모두 뒤지지 않는 후보가 Pareto예요.
                </figcaption>
              </figure>
            )}
          </Card>
        </aside>
      </div>

      <Modal
        open={!!applyTarget}
        onOpenChange={(o) => !o && setApplyTarget(null)}
        title={applyTarget ? `${applyTarget.label}(v${applyTarget.version_seq})를 활성 버전으로 적용할까요?` : ""}
        description="Playground와 이후 평가의 기본 구성이 바뀌어요. 이전 버전 이력은 지워지지 않고, 적용 후 바로 되돌릴 수 있어요."
        footer={
          <>
            <Button onClick={() => setApplyTarget(null)}>취소</Button>
            <Button variant="primary" disabled={apply.isPending} onClick={() => applyTarget && apply.mutate(applyTarget)}>
              적용
            </Button>
          </>
        }
      >
        {applyTarget && (
          <ul className="preflight__list">
            <li>
              현재 활성 {vLabel(e.active_version_id)} → {applyTarget.label} v{applyTarget.version_seq}
            </li>
            <li>
              {METRIC_LABEL[e.primary_metric] ?? e.primary_metric}@{f.k}: {metricValue(applyTarget.metrics[e.primary_metric])} ({denominators(applyTarget.metrics[e.primary_metric])})
            </li>
            <li className={f.split === "test" ? undefined : "preflight__warn"}>
              {f.split === "test" ? "잠긴 test split으로 평가한 결과예요." : "잠긴 test split으로는 아직 평가하지 않았어요 — 최종 확인은 평가 화면에서 test로 한 번 실행하세요."}
            </li>
          </ul>
        )}
      </Modal>
    </div>
  );
}
