import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";

interface Usage { metric: string; used: number | null; limit: number | null; unit: string; source: string; warning: string }
interface Deploy { mode: string; url: string | null; protection_verified: boolean | null; backup: unknown; jobs_backend: string }
interface Session { id: string; device: string; expires_at: string; current: boolean }
interface AuthEvent { kind: string; created_at: string }
export function DeploySettings() {
  const qc = useQueryClient();
  const deploy = useQuery({ queryKey: ["deploy"], queryFn: () => api.get<Deploy>("/settings/deploy") });
  const remote = deploy.data?.mode === "vercel";
  const usage = useQuery({ queryKey: ["platform-usage"], queryFn: () => api.get<Usage[]>("/usage/platform"), enabled: remote });
  const sessions = useQuery({ queryKey: ["owner-sessions"], queryFn: () => api.get<Session[]>("/auth/sessions"), enabled: remote });
  const events = useQuery({ queryKey: ["owner-events"], queryFn: () => api.get<AuthEvent[]>("/auth/events"), enabled: remote });
  const revoke = useMutation({ mutationFn: (id: string) => api.del(`/auth/sessions/${id}`), onSuccess: () => qc.invalidateQueries({ queryKey: ["owner-sessions"] }) });
  const logout = useMutation({ mutationFn: () => api.post("/auth/logout"), onSuccess: () => { qc.clear(); window.location.reload(); } });
  const pending = useQuery({ queryKey: ["remote-pending"], queryFn: () => api.get<string[]>("/remote/jobs/pending"), enabled: remote, refetchInterval: 10000 });
  const advance = useMutation({ mutationFn: (id: string) => api.post(`/remote/jobs/${id}:advance`), onSuccess: () => qc.invalidateQueries({ queryKey: ["remote-pending"] }) });
  if (deploy.isPending) return <p>배포 상태 확인 중…</p>;
  if (deploy.isError) return <p role="alert">{errorMessage(deploy.error)}</p>;
  if (!remote) return <section><h2>배포 안 함 · 로컬 실행</h2><p>현재 이 PC에서 실행 중이에요. 원격 계정 연결은 소유자가 직접 진행해야 해요.</p><a href="https://vercel.com/docs/deployment-protection" target="_blank" rel="noreferrer">Vercel 배포 보호 안내</a></section>;
  return <section><h2>배포·접근</h2><p>{deploy.data?.url ?? "배포 URL 미확인"}</p>
    <h3>배포 보호 확인</h3><p>All Deployments 보호 및 익명 접근 차단을 Vercel 콘솔과 curl로 확인해야 해요. 앱이 자동 인증하지 않아요.</p>
    <h3>사용량·한도</h3><table><thead><tr><th>항목</th><th>측정</th><th>한도</th><th>상태</th></tr></thead><tbody>{usage.data?.map((u) => <tr key={u.metric}><td>{u.metric}</td><td>{u.used ?? "—"} {u.unit} · {u.source}</td><td>{u.limit ?? "—"}</td><td>{u.warning}</td></tr>)}</tbody></table>
    {usage.isError && <p role="alert">{errorMessage(usage.error)}</p>}
    <h3>백업</h3><pre>{JSON.stringify(deploy.data?.backup ?? "미확인", null, 2)}</pre>
    <h3>원격 작업</h3><p>현재 검색 평가만 한 문항씩 체크포인트를 남겨 재개할 수 있어요. 탭 기반 수동 진행이며 클라우드 큐는 검증되지 않았어요.</p>
    {pending.data?.map((id) => <p key={id}>{id} <button disabled={advance.isPending} onClick={() => advance.mutate(id)}>다음 조각 실행</button></p>)}
    {(pending.isError || advance.isError) && <p role="alert">{errorMessage(pending.error ?? advance.error)}</p>}
    <h3>접근 세션</h3><button disabled={logout.isPending} onClick={() => logout.mutate()}>로그아웃</button>
    {sessions.data?.map((s) => <p key={s.id}>{s.device} · 만료 {s.expires_at} {s.current ? "· 현재 기기" : <button disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}>세션 해제</button>}</p>)}
    {revoke.isError && <p role="alert">{errorMessage(revoke.error)}</p>}
    <h3>최근 인증 이력</h3><ul>{events.data?.map((e, i) => <li key={i}>{e.kind} · {e.created_at}</li>)}</ul>
  </section>;
}
