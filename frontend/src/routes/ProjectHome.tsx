// P01 프로젝트 홈 (STEP 02 골격 — 변화 요약·기록은 STEP 07에서 완성)
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, errorMessage, type Overview } from "../api/client";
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

      <div className="grid-2">
        <div>
          <Card emphasis title="다음 할 일">
            <p>{d.next_action.reason}</p>
            <Button variant="primary" onClick={() => nav(d.next_action.href)}>
              {d.next_action.label}
            </Button>
          </Card>
          <Card title="마지막 평가 이후 변화">
            <p className="muted">{d.change_summary}</p>
          </Card>
          <Card title="최근 기록">
            <p className="muted">아직 기록이 없어요 — 색인·평가를 실행하면 여기에 쌓여요.</p>
          </Card>
        </div>
        <Card title="진행 단계">
          <ol className="stages">
            {d.stages.map((s) => (
              <li key={s.key}>
                <span>{s.label}</span>
                <span className="row">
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
