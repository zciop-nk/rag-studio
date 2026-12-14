import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";

type Snapshot = { id: string; seq: number; documents: { id: string; name: string; revision_id: string }[] };
type Hit = { document_id: string; revision_id: string; name: string; page: number; similarity: number };
type Result = { candidate_count: number; hits: Hit[]; model_sha256: string };

export function VisualSearchPanel({ pid }: { pid: string }) {
  const [sid, setSid] = useState("");
  const [rid, setRid] = useState("");
  const [question, setQuestion] = useState("");
  const [confirm, setConfirm] = useState(false);
  const snapshots = useQuery({ queryKey: ["visual-snapshots", pid], queryFn: () => api.get<Snapshot[]>(`/projects/${pid}/snapshots`) });
  const search = useMutation({ mutationFn: () => api.post<Result>(`/projects/${pid}/visual-search`, {
    snapshot_id: sid, revision_id: rid || null, question, confirm_local: confirm,
  }) });
  return <details className="card"><summary>이미지·PDF 페이지 검색 (실험)</summary>
    <p>로컬 CLIP 모델로 시각 자료를 검색해요. 최대 20페이지이며 유사도는 정답 확률이 아니에요.</p>
    <label>스냅샷 <select value={sid} onChange={e => { setSid(e.target.value); setRid(""); search.reset(); }}>
      <option value="">선택</option>{snapshots.data?.map(s => <option key={s.id} value={s.id}>스냅샷 {s.seq}</option>)}
    </select></label>
    <label>원본 <select value={rid} onChange={e => { setRid(e.target.value); search.reset(); }}>
      <option value="">전체</option>{snapshots.data?.find(s => s.id === sid)?.documents?.map(d => <option key={d.revision_id} value={d.revision_id}>{d.name}</option>)}
    </select></label>
    <label>시각 검색 질문 <input value={question} maxLength={1000} onChange={e => { setQuestion(e.target.value); search.reset(); }} /></label>
    <label><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> 로컬 모델 실행에 동의</label>
    <button type="button" disabled={!sid || !question.trim() || !confirm || search.isPending} onClick={() => search.mutate()}>{search.isPending ? "검색 중…" : "시각 검색"}</button>
    {search.isError && <p role="alert">{errorMessage(search.error)}</p>}
    {search.data && <div aria-live="polite"><p>{search.data.candidate_count}개 후보 · 모델 해시 {search.data.model_sha256.slice(0, 12)}</p>
      <ol>{search.data.hits.map(h => <li key={h.revision_id + ":" + h.page}>{h.name} · {h.page}페이지 · 유사도 {h.similarity.toFixed(3)}</li>)}</ol></div>}
  </details>;
}
