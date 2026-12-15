// Project home: lead with the next concrete action and current readiness, not technical experiments.
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, errorMessage, type Overview } from "../api/client";
import { JOB_KIND, JOB_STATUS, formatTime } from "../components/status";
import { SemanticGraphPanel } from "./SemanticGraphPanel";
import { Badge, Button, Card, Notice, Spinner } from "../components/ui";

const STAGE_TONE = { done: "ok", todo: "neutral", unavailable: "warn" } as const;
const STAGE_TEXT = { done: "확인 완료", todo: "미확인", unavailable: "사용 불가" } as const;

export function ProjectHome() {
  const { pid = "" } = useParams();
  const nav = useNavigate();
  const ov = useQuery({
    queryKey: ["overview", pid],
    queryFn: () => api.get<Overview>(`/projects/${pid}/overview`),
    refetchOnMount: "always",
    refetchInterval: (q) => q.state.data?.recent_jobs.some(j => j.status === "queued" || j.status === "running") ? 2000 : false,
  });

  if (ov.isLoading) return <Spinner />;
  if (ov.isError) return <Notice tone="err">{errorMessage(ov.error)} <Button size="sm" onClick={()=>void ov.refetch()}>다시 확인</Button></Notice>;
  const d = ov.data!;
  const done = d.readiness.filter(s=>s.status==="done").length;
  const indexReady = d.readiness.some(s=>s.key==="index"&&s.status==="done");
  const sourceBlocked = ["review_sources","refresh_snapshot"].includes(d.next_action.kind);
  const evaluated = d.readiness.some(s=>s.key==="quality"&&s.status==="done");
  const base = `/projects/${pid}`;

  return (
    <div className="page project-home">
      <header className="page__head">
        <div>
          <h1 className="page__title">{d.project.name}</h1>
          <p className="page__sub">자료 {d.source_count}개 · 비용 한도 {d.project.budget_limit.toLocaleString("ko-KR")}원</p>
        </div>
        <Link to={base+"/settings"}>프로젝트 설정</Link>
      </header>

      <section aria-label="지금 할 일" className="project-home__next">
        <p className="muted">다음 할 일</p>
        <h2>{d.next_action.label}</h2>
        <p>{d.next_action.reason}</p>
        {sourceBlocked&&<p className="muted">현재 자료의 처리 상태를 확인한 뒤 질문과 내보내기를 진행하세요.</p>}
        <div className="row wrap">
          <Button variant="primary" onClick={() => nav(d.next_action.href)}>{d.next_action.label}</Button>
          {indexReady&&!sourceBlocked&&d.next_action.kind!=="open_playground"&&<Button onClick={()=>nav(base+"/playground")}>실제 질문으로 확인</Button>}
          {evaluated&&indexReady&&!sourceBlocked&&<Button onClick={()=>nav(base+"/export")}>내보내기 점검</Button>}
        </div>
      </section>

      <section aria-label="현재 RAG 준비 상태" className="project-home__section">
        <div className="project-home__heading">
          <h2>현재 RAG 준비 상태</h2>
          <span className="muted">{done}/{d.readiness.length}개 확인</span>
        </div>
        <progress className="project-home__progress" aria-label="실행 기록으로 확인한 준비 단계" value={done} max={Math.max(1,d.readiness.length)}/>
        <p className="muted">실제 실행 기록 기준이에요. 준비 단계 완료는 답변 정확도나 평가 합격을 뜻하지 않아요.</p>
        <ol className="project-home__steps">
          {d.readiness.map((s,i)=>(
            <li key={s.key}>
              <span className="project-home__step-number" aria-hidden="true">{i+1}</span>
              <div className="project-home__step-copy">
                <Link to={s.href}>{s.label}</Link>
                <p className="muted">{s.detail}</p>
              </div>
              <Badge tone={STAGE_TONE[s.status]}>{STAGE_TEXT[s.status]}</Badge>
            </li>
          ))}
        </ol>
      </section>

      <section aria-label="평가와 현재 구성" className="project-home__section">
        <h2>품질 확인</h2>
        <Card title="마지막 평가 이후 변화">
          <p className={d.change.comparable ? undefined : "muted"}>{d.change.sentence}</p>
          {d.change.evaluation_ids.length>0&&<p className="row wrap">{d.change.evaluation_ids.map((id,i)=>(
            <Link key={id} to={base+"/evaluations/"+id} className="mono">{d.change.evaluation_ids.length===2?(i===0?"이전 평가":"마지막 평가"):"마지막 평가"} {id}</Link>
          ))}</p>}
        </Card>
        <Card title="현재 구성">
          {d.active_version?<><p>활성 버전 v{d.active_version.seq}{d.active_version.note?` · ${d.active_version.note}`:""}</p><p className="row wrap"><Link to={base+"/builder/versions"}>버전 비교</Link><span className="muted mono">{d.active_version.config_hash.slice(0,12)}</span></p></>:<p className="muted">활성 버전이 없어요. 구성 추천 또는 Builder에서 첫 구성을 준비하세요.</p>}
        </Card>
      </section>

      <section aria-label="최근 기록 및 고급 실험" className="project-home__section">
        <details className="project-home__history">
          <summary>최근 기록 {d.recent_jobs.length}건</summary>
          <div className="row wrap"><Link to={base+"/jobs"}>실행 이력 전체</Link><span className="muted mono">{d.project.id}</span></div>
          {d.recent_jobs.length===0?<p className="muted">아직 실행 기록이 없어요.</p>:<ul className="project-home__jobs">{d.recent_jobs.map(j=>(
            <li key={j.id}><span>{JOB_KIND[j.kind]??j.kind}</span><Badge tone={JOB_STATUS[j.status].tone}>{JOB_STATUS[j.status].label}</Badge><time className="muted" dateTime={j.created_at}>{formatTime(j.created_at)}</time></li>
          ))}</ul>}
        </details>
        {d.source_count>0&&<SemanticGraphPanel key={pid} pid={pid}/>}
      </section>
    </div>
  );
}
