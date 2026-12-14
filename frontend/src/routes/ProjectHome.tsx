// P01 프로젝트 홈: 다음 할 일 · 마지막 평가 이후 변화(같은 조건일 때만 수치) · 진행 단계 · 현재 구성 · 최근 기록
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, errorMessage, type Overview } from "../api/client";
import { JOB_KIND, JOB_STATUS, formatTime } from "../components/status";
import { SemanticGraphPanel } from "./SemanticGraphPanel";
import { Badge, Button, Card, Notice, Spinner } from "../components/ui";

const STAGE_TONE = { done: "ok", todo: "neutral", unavailable: "warn" } as const;
const STAGE_TEXT = { done: "완료", todo: "할 일", unavailable: "사용 불가" } as const;

export function ProjectHome() {
  const { pid = "" } = useParams();
  const nav = useNavigate();
  const ov = useQuery({ queryKey: ["overview", pid], queryFn: () => api.get<Overview>(`/projects/${pid}/overview`) });

  if (ov.isLoading) return <Spinner />;
  if (ov.isError) return <Notice tone="err">{errorMessage(ov.error)}</Notice>;
  const d = ov.data!;

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1 className="page__title">{d.project.name}</h1>
          <p className="page__sub">
            {d.project.id} · 자료 {d.source_count}개 · 비용 한도 {d.project.budget_limit.toLocaleString("ko-KR")}원
          </p>
        </div>
        <Link to={`/projects/${pid}/settings`}>프로젝트 설정</Link>
      </header>

      <SemanticGraphPanel key={pid} pid={pid} />
      <div className="grid-2">
        <div>
          <Card emphasis title="다음 할 일">
            <p>{d.next_action.reason}</p>
            <Button variant="primary" onClick={() => nav(d.next_action.href)}>
              {d.next_action.label}
            </Button>
          </Card>
          <Card title="마지막 평가 이후 변화">
            <p className={d.change.comparable ? undefined : "muted"}>{d.change.sentence}</p>
            {d.change.evaluation_ids.length > 0 && (
              <p className="row wrap">
                {d.change.evaluation_ids.map((id, i) => (
                  <Link key={id} to={`/projects/${pid}/evaluations/${id}`} className="mono">
                    {d.change.evaluation_ids.length === 2 ? (i === 0 ? "이전 평가" : "마지막 평가") : "마지막 평가"} {id}
                  </Link>
                ))}
              </p>
            )}
          </Card>
          <Card title="현재 구성">
            {d.active_version ? (
              <p>
                활성 버전 v{d.active_version.seq}
                {d.active_version.note ? ` · ${d.active_version.note}` : ""} <span className="muted mono">{d.active_version.config_hash.slice(0, 12)}</span>{" "}
                <Link to={`/projects/${pid}/builder/versions`}>버전 비교</Link>
              </p>
            ) : (
              <p className="muted">활성 버전이 없어요 — Builder에서 버전을 저장·적용하세요.</p>
            )}
          </Card>
          <Card title="최근 기록" actions={<Link to={`/projects/${pid}/jobs`}>실행 이력 전체</Link>}>
            {d.recent_jobs.length === 0 ? (
              <p className="muted">아직 기록이 없어요 — 색인·평가를 실행하면 여기에 쌓여요.</p>
            ) : (
              <table className="table">
                <tbody>
                  {d.recent_jobs.map((j) => (
                    <tr key={j.id}>
                      <td>{JOB_KIND[j.kind] ?? j.kind}</td>
                      <td>
                        <Badge tone={JOB_STATUS[j.status].tone}>{JOB_STATUS[j.status].label}</Badge>
                      </td>
                      <td className="muted">{formatTime(j.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </div>
        <Card title="현재 RAG 준비 상태">
          <p className="muted">현재 자료와 활성 버전의 실제 기록만 확인해요. 모든 단계가 완료돼도 답변 품질이 보장되는 것은 아니에요.</p>
          <ol className="stages">
            {d.readiness.map((s) => (
              <li key={s.key}>
                <Link to={s.href}>{s.label}</Link>
                <span className="row wrap">
                  <span className="muted">{s.detail}</span>
                  <Badge tone={STAGE_TONE[s.status]}>{STAGE_TEXT[s.status]}</Badge>
                </span>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </div>
  );
}
