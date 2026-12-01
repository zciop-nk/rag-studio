// P18 실행 이력 / P18-E 실패 상세
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type JobEventItem, type JobInfo, type JobStatus } from "../api/client";
import { Badge, Button, Card, EmptyState, Notice, Segmented, Spinner } from "../components/ui";
import { useToast } from "../components/Toast";
import { JOB_KIND, JOB_STATUS, formatTime } from "../components/status";

type Filter = "all" | "active" | "problem";
const ACTIVE: JobStatus[] = ["queued", "running"];
const PROBLEM: JobStatus[] = ["failed", "partial", "interrupted"];
const HEARTBEAT_STALE_MS = 30_000;

export function JobsPage() {
  const { pid = "" } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [filter, setFilter] = useState<Filter>("all");
  const [selected, setSelected] = useState<string | null>(null);

  const jobs = useQuery({
    queryKey: ["jobs", pid],
    queryFn: () => api.get<JobInfo[]>(`/projects/${pid}/jobs`),
    refetchInterval: (q) => ((q.state.data ?? []).some((j) => ACTIVE.includes(j.status)) ? 1000 : false),
  });
  const all = jobs.data ?? [];
  const sel = all.find((j) => j.id === selected) ?? all[0] ?? null;
  const events = useQuery({
    queryKey: ["job-events", sel?.id, sel?.status, sel?.progress_done],
    enabled: !!sel,
    queryFn: () => api.get<JobEventItem[]>(`/jobs/${sel!.id}/events`),
  });

  const act = useMutation({
    mutationFn: ({ id, op }: { id: string; op: "cancel" | "retry" }) => api.post<JobInfo>(`/jobs/${id}:${op}`),
    onSuccess: (j, v) => {
      qc.invalidateQueries({ queryKey: ["jobs", pid] });
      if (v.op === "retry") {
        setSelected(j.id);
        toast({ tone: "neutral", message: `새 실행 ${j.id}을 시작했어요 — 이전 기록은 그대로 남겨 뒀어요.` });
      } else toast({ tone: "neutral", message: "취소를 요청했어요 — 지금 처리 중인 항목이 끝나면 멈춰요." });
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });

  if (jobs.isLoading) return <Spinner />;
  if (jobs.isError) return <Notice tone="err">{errorMessage(jobs.error)}</Notice>;
  const shown = all.filter((j) => (filter === "all" ? true : filter === "active" ? ACTIVE.includes(j.status) : PROBLEM.includes(j.status)));

  return (
    <div className="page page--wide">
      <header className="page__head">
        <div>
          <h1 className="page__title">실행 이력</h1>
          <p className="page__sub">모든 비동기 작업의 진행·실패·중단을 있는 그대로 보여 줘요. 진행률은 처리한 항목 수 / 전체 항목 수예요.</p>
        </div>
      </header>
      <div className="grid-2">
        <Card
          title="작업"
          actions={
            <Segmented<Filter>
              label="상태 필터"
              value={filter}
              onChange={setFilter}
              options={[
                { value: "all", label: `전체 ${all.length}` },
                { value: "active", label: "진행 중" },
                { value: "problem", label: "확인 필요" },
              ]}
            />
          }
        >
          {shown.length === 0 ? (
            <EmptyState title="작업이 없어요" body="자료를 올리거나 스냅샷을 만들면 여기에 기록돼요." actions={<Link to={`/projects/${pid}/sources`}>자료로 가기</Link>} />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>종류</th>
                  <th>진행</th>
                  <th>상태</th>
                  <th>시작</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((j) => (
                  <tr key={j.id} className={j.id === sel?.id ? "is-selected" : ""} onClick={() => setSelected(j.id)}>
                    <td>
                      <button type="button" className="link" onClick={() => setSelected(j.id)}>
                        {JOB_KIND[j.kind] ?? j.kind}
                      </button>
                      <div className="muted mono">{j.id}</div>
                    </td>
                    <td>
                      {j.progress_done} / {j.progress_total || "—"}
                      {j.failed_items > 0 && <span className="muted"> · 실패 {j.failed_items}</span>}
                    </td>
                    <td>
                      <Badge tone={JOB_STATUS[j.status].tone}>{JOB_STATUS[j.status].label}</Badge>
                    </td>
                    <td className="muted">{formatTime(j.started_at ?? j.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>

        {sel && <JobDetail job={sel} events={events.data ?? []} onAct={(op) => act.mutate({ id: sel.id, op })} pid={pid} />}
      </div>
    </div>
  );
}

function JobDetail({ job, events, onAct, pid }: { job: JobInfo; events: JobEventItem[]; onAct: (op: "cancel" | "retry") => void; pid: string }) {
  const st = JOB_STATUS[job.status];
  const pct = job.progress_total ? Math.round((job.progress_done / job.progress_total) * 100) : 0;
  // 렌더 시점 기준 heartbeat 경과(진행 중 작업은 1초마다 다시 그려진다)
  // eslint-disable-next-line react-hooks/purity
  const now = Date.now();
  const stale = job.status === "running" && job.heartbeat_at && now - new Date(job.heartbeat_at).getTime() > HEARTBEAT_STALE_MS;
  const failed = ["failed", "partial", "interrupted"].includes(job.status);
  const logTail = events.filter((e) => e.type !== "progress").slice(-20);
  return (
    <Card title={`${JOB_KIND[job.kind] ?? job.kind} · ${job.id}`} actions={<Badge tone={st.tone}>{st.label}</Badge>}>
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={job.progress_total} aria-valuenow={job.progress_done} aria-label="진행률">
        <div className="progress__bar" style={{ width: `${pct}%` }} />
      </div>
      <p className="muted">
        {job.progress_done} / {job.progress_total || "—"} 항목 · 실패 {job.failed_items} · 시작 {formatTime(job.started_at)} · 끝 {formatTime(job.ended_at)}
      </p>
      {stale && <Notice tone="warn">작업이 30초 넘게 응답하지 않아요 — rag-studio를 다시 시작하면 ‘중단됨’으로 바뀌고 새로 실행할 수 있어요.</Notice>}
      {job.retry_of && <p className="muted">재시도: 원래 작업 {job.retry_of}</p>}

      {failed && job.error && (
        <section className="failure" aria-label="실패 상세">
          <h3 className="section-title">무엇이 일어났나요</h3>
          <p>{job.status === "interrupted" ? "작업이 끝나기 전에 멈췄어요." : job.status === "partial" ? "일부 항목만 처리했어요." : "작업이 실패했어요."}</p>
          <h3 className="section-title">왜</h3>
          <p>{job.error.message}</p>
          <dl className="kv">
            <dt>단계</dt>
            <dd>{job.error.stage ?? "—"}</dd>
            <dt>오류 코드</dt>
            <dd className="mono">{job.error.code}</dd>
          </dl>
          <h3 className="section-title">다음 행동</h3>
          <p className="muted">처리된 결과와 입력은 그대로 보관했어요. 실패한 항목은 자료 화면에서 이유를 확인할 수 있어요.</p>
        </section>
      )}

      <div className="row wrap">
        {(job.status === "queued" || job.status === "running") && (
          <Button onClick={() => onAct("cancel")} disabled={job.cancel_requested}>
            {job.cancel_requested ? "취소 요청됨" : "취소"}
          </Button>
        )}
        {failed || job.status === "cancelled" ? (
          job.error?.retryable === false ? (
            <span className="muted">다시 실행해도 같은 이유로 실패해요 — 원인을 먼저 해결하세요.</span>
          ) : (
            <Button variant="primary" onClick={() => onAct("retry")}>
              새 실행으로 다시
            </Button>
          )
        ) : null}
        <Link to={`/projects/${pid}/sources`}>자료 화면</Link>
      </div>

      <h3 className="section-title">로그</h3>
      <ol className="log" aria-label="작업 로그">
        {logTail.length === 0 ? <li className="muted">기록이 없어요</li> : logTail.map((e) => <li key={e.id}>{formatTime(e.created_at)} · {e.message}</li>)}
      </ol>
    </Card>
  );
}
