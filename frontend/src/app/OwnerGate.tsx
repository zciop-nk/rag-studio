import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type Project } from "../api/client";

interface Auth { mode: "local" | "vercel"; authenticated: boolean; configured: boolean; read_only: boolean }
interface Entry { id?: string; job_id?: string; name?: string; status?: string; created_at?: string }
export function OwnerGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["owner-status"], queryFn: () => api.get<Auth>("/auth/status"), retry: false, refetchInterval: (q) => q.state.data?.mode === "vercel" ? 30000 : false });
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const login = useMutation({ mutationFn: () => api.post("/auth/session", { password, remember }), onSettled: () => setPassword(""), onSuccess: () => qc.invalidateQueries({ queryKey: ["owner-status"] }) });
  useEffect(() => {
    const expired = () => { qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "owner-status" }); void qc.invalidateQueries({ queryKey: ["owner-status"] }); };
    window.addEventListener("rs-auth-required", expired);
    return () => window.removeEventListener("rs-auth-required", expired);
  }, [qc]);
  if (status.isPending) return <main className="page">접근 상태 확인 중…</main>;
  if (status.isError) return <main className="page"><p role="alert">{errorMessage(status.error)}</p><button onClick={() => void status.refetch()}>다시 확인</button></main>;
  if (status.data.mode === "local") return <>{children}</>;
  if (!status.data.authenticated) return <main className="page"><h1>RAG Studio · 소유자 확인</h1><p>개인 작업 공간에 접근하려면 소유자 암호를 확인해 주세요.</p>
    {!status.data.configured ? <p role="alert">관리자가 배포 환경의 OWNER_PASSWORD_HASH를 설정해야 해요.</p> : <form onSubmit={(e) => { e.preventDefault(); login.mutate(); }}>
      <label>소유자 암호 <input type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      <p><label><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> 30일 동안 이 기기 기억</label></p>
      <button type="submit" disabled={!password || login.isPending}>소유자 확인</button>
      {login.isError && <p role="alert">{errorMessage(login.error)}</p>}
    </form>}</main>;
  if (status.data.read_only) return <MobileResults />;
  return <>{children}</>;
}
function MobileResults() {
  const qc = useQueryClient();
  const projects = useQuery({ queryKey: ["mobile-projects"], queryFn: () => api.get<Project[]>("/projects") });
  const [pid, setPid] = useState("");
  const evaluations = useQuery({ queryKey: ["mobile-evaluations", pid], queryFn: () => api.get<Entry[]>(`/projects/${pid}/evaluations`), enabled: !!pid });
  const jobs = useQuery({ queryKey: ["mobile-jobs", pid], queryFn: () => api.get<Entry[]>(`/projects/${pid}/jobs`), enabled: !!pid });
  const logout = useMutation({ mutationFn: () => api.post("/auth/logout"), onSuccess: () => { qc.clear(); void qc.invalidateQueries({ queryKey: ["owner-status"] }); window.location.reload(); } });
  const rows = (entries: Entry[] | undefined) => entries?.length ? <ul>{entries.map((e, i) => <li key={e.id ?? e.job_id ?? i}>{e.name ?? e.id ?? e.job_id} · {e.status ?? "기록"} · {e.created_at ?? ""}</li>)}</ul> : <p>기록 없음</p>;
  return <main className="page"><h1>RAG Studio</h1><p>휴대폰 읽기 전용 · 편집과 실행은 데스크톱에서 이용하세요.</p>
    <button onClick={() => logout.mutate()} disabled={logout.isPending}>로그아웃</button>
    <p><label>프로젝트 <select value={pid} onChange={(e) => setPid(e.target.value)}><option value="">선택</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label></p>
    {projects.isError && <p role="alert">{errorMessage(projects.error)}</p>}
    {pid && <><h2>평가 기록</h2>{evaluations.isError ? <p role="alert">{errorMessage(evaluations.error)}</p> : rows(evaluations.data)}<h2>실행 이력</h2>{jobs.isError ? <p role="alert">{errorMessage(jobs.error)}</p> : rows(jobs.data)}</>}
  </main>;
}
