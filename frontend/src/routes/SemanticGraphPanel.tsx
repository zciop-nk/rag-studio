import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";

type Snapshot = { id: string; seq: number };
type Chunk = { id: string; text: string };
type Edge = { subject: string; relation: string; object: string; quote: string; chunk_id: string; char_start: number; char_end: number };
type Graph = { status: string; edges: Edge[]; sampled_chunks?: number };

export function SemanticGraphPanel({ pid }: { pid: string }) {
  const [sid, setSid] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [term, setTerm] = useState("");
  const snapshots = useQuery({ queryKey: ["semantic-snapshots", pid], queryFn: () => api.get<Snapshot[]>(`/projects/${pid}/snapshots`) });
  const chunks = useQuery({ queryKey: ["semantic-chunks", pid, sid], enabled: !!sid, queryFn: () => api.get<{ items: Chunk[] }>(`/projects/${pid}/chunks?snapshot_id=${encodeURIComponent(sid)}&limit=50`) });
  const path = `/projects/${pid}/snapshots/${sid}/semantic-graph`;
  const graph = useQuery({ queryKey: ["semantic-graph", pid, sid, term], enabled: !!sid, queryFn: () => api.get<Graph>(path + (term.trim() ? `?query=${encodeURIComponent(term)}` : "")) });
  const build = useMutation({ mutationFn: () => api.post<Graph>(path, { chunk_ids: selected, confirm_local: confirm }), onSuccess: () => { void graph.refetch(); } });
  return <details className="card"><summary>의미 관계 그래프 (실험)</summary>
    <p>로컬 qwen2.5:3b로 관계 초안을 만들어요. 인용문이 일치해도 관계의 진실성이 검증된 것은 아니에요.</p>
    <label>스냅샷 <select disabled={build.isPending} value={sid} onChange={e => { setSid(e.target.value); setSelected([]); setTerm(""); build.reset(); }}>
      <option value="">선택</option>{snapshots.data?.map(s => <option key={s.id} value={s.id}>스냅샷 {s.seq}</option>)}
    </select></label>
    <p>첫 50개 청크 중 최대 8개 선택 · 현재 선택 {selected.length}개</p>
    <div>{chunks.data?.items.map(c => <label key={c.id} style={{ display: "block" }}>
      <input type="checkbox" disabled={build.isPending || (!selected.includes(c.id) && selected.length >= 8)} checked={selected.includes(c.id)} onChange={e => setSelected(old => e.target.checked ? [...old, c.id] : old.filter(x => x !== c.id))} /> {c.text.slice(0, 120)}
    </label>)}</div>
    <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> 로컬 실행 동의</label>
    <button type="button" disabled={!sid || !selected.length || !confirm || build.isPending} onClick={() => build.mutate()}>{build.isPending ? "추출 중…" : "관계 초안 만들기"}</button>
    {build.isError && <p role="alert">{errorMessage(build.error)}</p>}
    {graph.isError && <p role="alert">{errorMessage(graph.error)}</p>}
    {graph.data?.status !== "not_built" && graph.data && <div aria-live="polite">
      <label>개체명으로 관계 검색 <input value={term} onChange={e => setTerm(e.target.value)} /></label>
      <p>미검증 관계 {graph.data.edges.length}개</p>
      <ul>{graph.data.edges.map((e, i) => <li key={e.chunk_id + ":" + i}><strong>{e.subject} → {e.relation} → {e.object}</strong><p>{e.quote}</p><small>청크 {e.chunk_id} · 문자 {e.char_start}–{e.char_end}</small></li>)}</ul>
    </div>}
  </details>;
}
