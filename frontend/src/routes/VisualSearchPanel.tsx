import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";

type Snapshot = { id: string; seq: number; documents: { id: string; name: string; revision_id: string }[] };
type Hit = { document_id: string; revision_id: string; name: string; page: number; similarity: number; visual_rank: number; text_rank: number | null; fusion_score: number | null };
type Result = { candidate_count: number; hits: Hit[]; model_sha256: string; strategy: string; text_matched_pages: number; embedding_cache: { enabled: boolean; hit: boolean } };
type Answer = { answer: string | null; status: string; model: string; evidence: { document_id: string; revision_id: string; page: number; source_sha256: string } };

export function VisualSearchPanel({ pid }: { pid: string }) {
  const [sid, setSid] = useState("");
  const [rid, setRid] = useState("");
  const [question, setQuestion] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [fuse,setFuse]=useState(false);
  const [cache,setCache]=useState(false);
  const [selected,setSelected]=useState<Hit|null>(null);
  const [answerConsent,setAnswerConsent]=useState(false);
  const snapshots = useQuery({ queryKey: ["visual-snapshots", pid], queryFn: () => api.get<Snapshot[]>(`/projects/${pid}/snapshots`) });
  const search = useMutation({ mutationFn: () => api.post<Result>(`/projects/${pid}/visual-search`, {
    snapshot_id: sid, revision_id: rid || null, question, confirm_local: confirm, include_text_search: fuse, use_embedding_cache: cache,
  }) });
  const answer=useMutation({mutationFn: (hit:Hit)=>api.post<Answer>(`/projects/${pid}/visual-search:answer`, {
    snapshot_id:sid,revision_id:hit.revision_id,page:hit.page,question,confirm_local:answerConsent,
  })});
  const reset=()=>{search.reset();answer.reset();setSelected(null);setAnswerConsent(false);};
  const busy=search.isPending||answer.isPending;
  return <details className="card"><summary>이미지·PDF 페이지 검색 (실험)</summary>
    <p>로컬 CLIP 모델로 시각 자료를 검색해요. 최대 20페이지이며 유사도는 정답 확률이 아니에요.</p>
    <label>스냅샷 <select disabled={busy} value={sid} onChange={e => { setSid(e.target.value); setRid(""); reset(); }}>
      <option value="">선택</option>{snapshots.data?.map(s => <option key={s.id} value={s.id}>스냅샷 {s.seq}</option>)}
    </select></label>
    <label>원본 <select disabled={busy} value={rid} onChange={e => { setRid(e.target.value); reset(); }}>
      <option value="">전체</option>{snapshots.data?.find(s => s.id === sid)?.documents?.map(d => <option key={d.revision_id} value={d.revision_id}>{d.name}</option>)}
    </select></label>
    <label>시각 검색 질문 <input disabled={busy} value={question} maxLength={1000} onChange={e => { setQuestion(e.target.value); reset(); }} /></label>
    <label><input type="checkbox" checked={confirm} disabled={busy} onChange={e => setConfirm(e.target.checked)} /> 로컬 모델 실행에 동의</label>
    <label><input type="checkbox" checked={fuse} disabled={busy} onChange={e=>{setFuse(e.target.checked);reset();}}/> 현재 RAG 텍스트 검색과 페이지 순위 결합 (실험)</label>
    <label><input type="checkbox" checked={cache} disabled={busy} onChange={e=>{setCache(e.target.checked);reset();}}/> 이 프로젝트에 이미지 임베딩 저장 (최근 검색 대상 1세트)</label>
    <button type="button" disabled={!sid || !question.trim() || !confirm || busy} onClick={() => {reset();search.mutate();}}>{search.isPending ? "검색 중…" : "시각 검색"}</button>
    {search.isError && <p role="alert">{errorMessage(search.error)}</p>}
    {search.data && <div aria-live="polite"><p>{search.data.candidate_count}개 후보 · 모델 해시 {search.data.model_sha256.slice(0, 12)}</p>
      <p>이미지 임베딩 캐시: {search.data.embedding_cache.enabled?(search.data.embedding_cache.hit?"재사용":"새로 계산"):"사용 안 함"}</p>
      <p>{search.data.strategy==="page_rrf"?`텍스트와 일치한 페이지 ${search.data.text_matched_pages}개 · 순위 결합`:"시각 유사도 순위"}</p>
      <ol>{search.data.hits.map(h => <li key={h.revision_id + ":" + h.page}>
        {h.name} · {h.page}페이지 · 시각 유사도 {h.similarity.toFixed(3)} · 시각 순위 {h.visual_rank} · 텍스트 순위 {h.text_rank??"없음"}
        <button type="button" disabled={busy} onClick={()=>{setSelected(h);setAnswerConsent(false);answer.reset();}}>이 페이지에 질문</button>
      </li>)}</ol></div>}
    {selected&&<div className="stack"><p>선택: {selected.name} · {selected.page}페이지. 로컬 Qwen2.5-VL 모델이 필요해요.</p>
      <label><input type="checkbox" disabled={busy} checked={answerConsent} onChange={e=>setAnswerConsent(e.target.checked)}/>선택한 페이지를 로컬 시각 모델에 전달하는 데 동의</label>
      <button type="button" disabled={busy||!answerConsent} onClick={()=>answer.mutate(selected)}>선택 페이지에서 답변 생성</button>
    </div>}
    {answer.isError&&<p role="alert">{errorMessage(answer.error)}</p>}
    {answer.data&&<div aria-live="polite"><p>미검증 시각 답변 · {answer.data.model}</p><p>{answer.data.answer??"근거 부족"}</p>
      <Link to={`/projects/${pid}/sources/${answer.data.evidence.document_id}/review?rev=${encodeURIComponent(answer.data.evidence.revision_id)}`}>원본 {answer.data.evidence.page}페이지 확인</Link>
      <p>원본 해시 {answer.data.evidence.source_sha256.slice(0,16)} · 전체 페이지 근거</p></div>}
  </details>;
}
