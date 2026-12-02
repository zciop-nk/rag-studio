// G01 모든 프로젝트 · 이어서 작업 / G01-E 첫 실행 · 빈 상태
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type Health, type Overview, type Project, type ProjectMode, type SystemInfo } from "../api/client";
import { Badge, Button, Card, EmptyState, Notice, Segmented, Spinner } from "../components/ui";
import { Menu } from "../components/Menu";
import { useToast } from "../components/Toast";
import { NewProjectModal } from "./NewProjectModal";

const MODE_LABEL: Record<ProjectMode, string> = { build: "구축", evaluate: "평가", template: "템플릿" };

function formatDate(iso: string) {
  return new Date(iso).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" });
}

export function ProjectsPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [modal, setModal] = useState<ProjectMode | null>(null);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"updated" | "name">("updated");

  const projects = useQuery({ queryKey: ["projects", sort], queryFn: () => api.get<Project[]>(`/projects?sort=${sort}`) });
  const archived = useQuery({
    queryKey: ["projects", "archived"],
    queryFn: async () => (await api.get<Project[]>("/projects?include_archived=true")).filter((p) => p.status === "archived"),
  });
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.get<Health>("/health"), retry: false });
  const info = useQuery({ queryKey: ["system-info"], queryFn: () => api.get<SystemInfo>("/system/info"), retry: false });

  const recent = (projects.data ?? []).slice(0, 5);
  const overviews = useQueries({
    queries: recent.map((p) => ({ queryKey: ["overview", p.id], queryFn: () => api.get<Overview>(`/projects/${p.id}/overview`) })),
  });

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (projects.data ?? []).filter((p) => !term || p.name.toLowerCase().includes(term) || p.id.includes(term));
  }, [projects.data, q]);

  const refresh = () => qc.invalidateQueries({ queryKey: ["projects"] });
  const sample = useMutation({
    mutationFn: () => api.post<Project>("/projects:sample"),
    onSuccess: (p) => {
      refresh();
      nav(`/projects/${p.id}`);
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const action = useMutation({
    mutationFn: ({ id, op }: { id: string; op: "archive" | "unarchive" | "duplicate" }) => api.post<Project>(`/projects/${id}:${op}`),
    onSuccess: (p, v) => {
      refresh();
      if (v.op === "archive")
        toast({ tone: "neutral", message: `‘${p.name}’을 보관했어요 — 목록 아래 ‘보관된 프로젝트’에서 다시 꺼낼 수 있어요.`, action: { label: "되돌리기", onClick: () => action.mutate({ id: p.id, op: "unarchive" }) } });
      if (v.op === "duplicate") toast({ tone: "ok", message: `‘${p.name}’을 만들었어요 — 설정만 복사하고 원문·평가 결과는 비워 뒀어요.` });
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });

  const engineDown = health.isError;

  if (projects.isLoading) return <Spinner />;
  if (projects.isError) return <Notice tone="err">{errorMessage(projects.error)}</Notice>;

  const empty = (projects.data ?? []).length === 0;

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1 className="page__title">{empty ? "무엇을 만들거나 점검할지부터 고르세요" : "모든 프로젝트"}</h1>
          <p className="page__sub">
            {empty ? "프로젝트마다 자료·구성·평가 기록이 따로 저장돼요." : "멈춘 지점에서 바로 이어서 하거나 새 프로젝트를 시작하세요."}
          </p>
        </div>
        {!empty && (
          <Button variant="primary" onClick={() => setModal("build")}>
            ＋ 새 프로젝트
          </Button>
        )}
      </header>

      <div className="row"><Link className="btn btn--secondary" to="/settings/storage">프로젝트 가져오기 (.rsproj)</Link></div>

      {engineDown && (
        <Notice tone="err">엔진을 시작하지 못했어요 — 백엔드에 연결할 수 없어요. 터미널의 rag-studio 로그를 확인하세요.</Notice>
      )}

      {empty ? (
        <>
          <div className="grid-3">
            <StartCard title="자료로 시작하기" body="PDF·DOCX·TXT 등 문서를 넣고 검색·답변 구성을 만들어요. 필요한 것: 문서 파일." cta="자료로 시작하기" disabled={engineDown} onClick={() => setModal("build")} />
            <StartCard title="연결해서 평가하기" body="이미 만든 RAG의 API를 연결해 같은 기준으로 평가해요. 필요한 것: API 주소." cta="연결해서 평가하기" disabled={engineDown} onClick={() => setModal("evaluate")} />
            <StartCard title="샘플 프로젝트 열기" body="가상 사내 규정 6개와 평가 질문 20개로 바로 둘러봐요. 누를 때만 만들어요." cta={sample.isPending ? "만드는 중…" : "샘플 프로젝트 열기"} disabled={engineDown || sample.isPending} onClick={() => sample.mutate()} />
          </div>
          <EnvLine health={health.data} info={info.data} />
        </>
      ) : (
        <>
          <Card title="이어서 작업">
            {recent.map((p, i) => {
              const ov = overviews[i]?.data;
              return (
                <div className="continue-row" key={p.id}>
                  <div>
                    <Link to={`/projects/${p.id}`}>{p.name}</Link>
                    <div className="row muted">
                      {p.modes.map((m) => (
                        <Badge key={m}>{MODE_LABEL[m]}</Badge>
                      ))}
                      <span>{formatDate(p.updated_at)}</span>
                    </div>
                  </div>
                  <div className="muted">{ov ? ov.next_action.reason : "다음 할 일 계산 중…"}</div>
                  {ov && (
                    <Button size="sm" onClick={() => nav(ov.next_action.href)}>
                      {ov.next_action.label}
                    </Button>
                  )}
                </div>
              );
            })}
          </Card>

          <div className="grid-3" aria-label="새로 시작하기">
            <StartCard title="새 RAG 구축" body="문서로 검색·답변 파이프라인을 만들어요." cta="구축으로 시작" onClick={() => setModal("build")} />
            <StartCard title="기존 RAG 평가" body="외부 RAG를 연결해 같은 기준으로 평가해요." cta="평가로 시작" onClick={() => setModal("evaluate")} />
            <StartCard title="템플릿에서 시작" body="저장한 구성을 골라 바로 시작해요." cta="템플릿으로 시작" onClick={() => setModal("template")} />
          </div>

          <Card
            title="전체 프로젝트"
            actions={
              <>
                <input
                  className="input"
                  type="search"
                  aria-label="이름·ID로 검색"
                  placeholder="이름·ID로 검색"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
                <Segmented label="정렬" value={sort} onChange={setSort} options={[{ value: "updated", label: "최근 수정" }, { value: "name", label: "이름" }]} />
              </>
            }
          >
            {filtered.length === 0 ? (
              <EmptyState title="검색 결과가 없어요" body="이름이나 ID 일부로 다시 찾아보세요." />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>이름</th>
                    <th>ID</th>
                    <th>방식</th>
                    <th>마지막 수정</th>
                    <th className="table__actions">
                      <span className="sr-only">행 메뉴</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((p) => (
                    <tr key={p.id} onDoubleClick={() => nav(`/projects/${p.id}`)}>
                      <td>
                        <Link to={`/projects/${p.id}`}>{p.name}</Link> {p.is_sample && <Badge tone="warn">샘플</Badge>}
                      </td>
                      <td className="muted">{p.id}</td>
                      <td>{p.modes.map((m) => MODE_LABEL[m]).join(" · ")}</td>
                      <td className="muted">{formatDate(p.updated_at)}</td>
                      <td className="table__actions">
                        <Menu
                          label={`${p.name} 메뉴`}
                          items={[
                            { label: "열기", onSelect: () => nav(`/projects/${p.id}`) },
                            { label: "복제(설정만)", onSelect: () => action.mutate({ id: p.id, op: "duplicate" }) },
                            { label: "보관", onSelect: () => action.mutate({ id: p.id, op: "archive" }) },
                          ]}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {(archived.data?.length ?? 0) > 0 && (
              <details className="muted">
                <summary>보관된 프로젝트 {archived.data?.length}개</summary>
                <ul>
                  {archived.data?.map((p) => (
                    <li key={p.id} className="row">
                      {p.name}
                      <Button size="sm" variant="ghost" onClick={() => action.mutate({ id: p.id, op: "unarchive" })}>
                        보관 해제
                      </Button>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Card>
          <EnvLine health={health.data} info={info.data} />
        </>
      )}

      <NewProjectModal mode={modal} onClose={() => setModal(null)} />
    </div>
  );
}

function StartCard({ title, body, cta, onClick, disabled }: { title: string; body: string; cta: string; onClick: () => void; disabled?: boolean }) {
  return (
    <Card>
      <h2 className="card__title">{title}</h2>
      <p className="muted">{body}</p>
      <Button variant="secondary" onClick={onClick} disabled={disabled}>
        {cta}
      </Button>
    </Card>
  );
}

function EnvLine({ health, info }: { health?: Health; info?: SystemInfo }) {
  return (
    <p className="muted" aria-label="이 PC 상태">
      이 PC: {health ? "엔진 연결됨" : "엔진 확인 중"} · {info ? `${info.mode === "local" ? "로컬" : "Vercel"} 모드 · DB ${info.db_dialect} · v${info.app_version}` : "—"} · 유료 API 기본 차단(0원) ·{" "}
      <Link to="/settings">앱 설정</Link>
    </p>
  );
}
