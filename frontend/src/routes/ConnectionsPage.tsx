// P17 연결 및 매핑: 실 HTTP 테스트 또는 JSONL을 공통 평가 결과로 가져오기.
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type DatasetInfo, type EvaluationSummary } from "../api/client";
import { Button, Card, Checkbox, Notice, SelectField, TextField } from "../components/ui";
import { OfficialScorerPanel } from "./OfficialScorerPanel";

type Connection = { id: string; config: { name: string; url: string }; capability: Record<string, boolean> | null; tested_at: string | null };
type TestResult = { capability: Record<string, boolean>; mapped: { answer: string | null; answer_status: string | null; candidates: unknown[] | null }; latency_ms: number };
const labels: Record<string, string> = { answer: "답변", candidate_locators: "후보 원문 위치", answer_status: "답변 상태", generation_evidence: "생성 입력 근거", stage_trace: "단계 trace" };

export function ConnectionsPage() {
  const { pid = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const base = `/projects/${pid}`;
  const list = useQuery({ queryKey: ["connections", pid], queryFn: () => api.get<Connection[]>(`${base}/connections`) });
  const datasets = useQuery({ queryKey: ["datasets", pid], queryFn: () => api.get<DatasetInfo[]>(`${base}/datasets`) });
  const frozen = (datasets.data ?? []).filter((d) => d.frozen && d.splits.dev > 0);
  const [params] = useSearchParams();
  const repeatId = params.get("repeat") || "";
  const prior = useQuery({queryKey:["evaluation",pid,repeatId],enabled:!!repeatId,queryFn:()=>api.get<EvaluationSummary>(`${base}/evaluations/${repeatId}`)});
  const fixed = prior.data?.external && prior.data.conditions?.split === "dev" ? prior.data.conditions : null;
  const [did, setDid] = useState("");
  const [k, setK] = useState(5);
  const [revision, setRevision] = useState("");
  const dataset = repeatId ? fixed?.dataset_id ?? "" : did || frozen[0]?.id || "";
  const evalK = fixed?.k ?? k;
  const valid = !!dataset && Number.isInteger(evalK) && evalK>=1 && evalK<=100 && (!repeatId || !!fixed);
  const conditions = {dataset_id:dataset,split:"dev",k:evalK,repeat_of:repeatId||null,revision_label:revision};
  const [name, setName] = useState("외부 RAG");
  const [url, setUrl] = useState("");
  const [keyEnv, setKeyEnv] = useState("");
  const [questionField, setQuestionField] = useState("question");
  const [answerPath, setAnswerPath] = useState("answer");
  const [candidatesPath, setCandidatesPath] = useState("");
  const [statusPath, setStatusPath] = useState("");
  const [candidateIdPath, setCandidateIdPath] = useState("");
  const [candidateMap, setCandidateMap] = useState("");
  const [cid, setCid] = useState("");
  const [question, setQuestion] = useState("");
  const [transfer, setTransfer] = useState(false);
  const [free, setFree] = useState(false);
  const [jsonl, setJsonl] = useState("");
  const [fileError, setFileError] = useState("");
  const [readingFile, setReadingFile] = useState(false);
  const packet = useMutation({ mutationFn: async (datasetId: string) => {
    const cases = await api.get<{ id: string; question: string; review_status: string; external_id?: string | null }[]>(`${base}/datasets/${datasetId}/cases?split=dev&status=reviewed`);
    const lines = cases.filter((c) => c.review_status === "reviewed").map((c) => JSON.stringify({ case_id: c.id, question: c.question, ...(c.external_id ? { external_id: c.external_id } : {}) }));
    if (!lines.length) throw new Error("검수된 dev 문항이 없어요.");
    const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "application/x-ndjson" }));
    const link = document.createElement("a");
    link.href = url; link.download = `${datasetId}-dev-questions.jsonl`;
    document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } });
  const connection = list.data?.find((c) => c.id === cid) ?? list.data?.[0];
  const mapping = () => {
    const idMap: unknown = candidateMap.trim() ? JSON.parse(candidateMap) : {};
    if (!idMap || typeof idMap !== "object" || Array.isArray(idMap)) throw new Error("ID 매핑은 JSON 객체여야 해요.");
    return { answer_path: answerPath.trim() || null, candidates_path: candidatesPath.trim() || null, status_path: statusPath.trim() || null, candidate_id_path: candidateIdPath.trim() || null, candidate_id_map: idMap };
  };
  const reset = () => { setTransfer(false); setFree(false); };
  const create = useMutation({ mutationFn: () => api.post<Connection>(`${base}/connections`, { name, url, question_field: questionField, api_key_env: keyEnv || null, mapping: mapping() }), onSuccess: (r) => { setCid(r.id); reset(); void qc.invalidateQueries({ queryKey: ["connections", pid] }); } });
  const test = useMutation({ mutationFn: () => api.post<TestResult>(`${base}/connections/${connection?.id}:test`, { question, confirm_external: transfer, confirm_no_cost: free }), onSuccess: () => { reset(); void qc.invalidateQueries({ queryKey: ["connections", pid] }); } });
  const evaluate = useMutation({ mutationFn: () => api.post<{ evaluation_id: string }>(`${base}/connections/${connection?.id}:evaluate`, { ...conditions, confirm_external: transfer, confirm_no_cost: free }), onSuccess: (r) => nav(`${base}/evaluations/${r.evaluation_id}`) });
  const imp = useMutation({ mutationFn: () => api.post<{ evaluation_id: string }>(`${base}/imports`, { ...conditions, mapping: mapping(), text: jsonl }), onSuccess: (r) => nav(`${base}/evaluations/${r.evaluation_id}`) });
  return (
    <div className="page page--wide">
      <header className="page__head"><div><h1 className="page__title">외부 RAG</h1><p className="page__sub">외부 시스템을 변경하지 않고 응답을 검증해요. 없는 값은 N/A로 평가합니다.</p></div></header>
      <Notice tone="neutral">외부 전송은 기본 차단이에요. <Link to="/settings/security">보안 설정</Link>에서 허용 호스트와 전송 설정을 먼저 확인하세요. HTTP는 무료 엔드포인트로 확인한 경우에만 실행할 수 있어요.</Notice>
      {repeatId && <Notice tone={fixed?"neutral":"warn"}>{fixed?`기존 DEV ${repeatId} · 평가셋 v${fixed.dataset_version} · K=${fixed.k} 고정. 수정한 외부 RAG를 연결하거나 결과를 가져오세요.`:"기존 DEV 평가 조건 확인 중 또는 연결할 수 없는 평가예요."}{prior.isError && errorMessage(prior.error)}</Notice>}
      <Card title="연결 및 응답 매핑">
        <div className="grid-cols-2">
          <TextField id="ext-name" label="연결 이름" value={name} onChange={(e) => setName(e.target.value)} />
          <TextField id="ext-url" label="HTTPS 엔드포인트" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/query" />
          <TextField id="ext-key" label="키 환경 변수 이름 (선택)" value={keyEnv} onChange={(e) => setKeyEnv(e.target.value)} hint="RS_EXT_RAG_로 시작하는 이름만 입력하세요. 키 값은 넣지 마세요." />
          <TextField id="ext-question" label="요청 질문 필드" value={questionField} onChange={(e) => setQuestionField(e.target.value)} />
          <TextField id="ext-answer" label="응답 답변 경로" value={answerPath} onChange={(e) => setAnswerPath(e.target.value)} />
          <TextField id="ext-candidates" label="후보 배열 경로 (선택)" value={candidatesPath} onChange={(e) => setCandidatesPath(e.target.value)} hint="없으면 검색 지표 N/A" />
          <TextField id="ext-status" label="명시적 답변 상태 경로 (선택)" value={statusPath} onChange={(e) => setStatusPath(e.target.value)} />
        </div>
        <TextField id="ext-candidate-id" label="후보 객체 안의 외부 ID 경로 (선택)" value={candidateIdPath} onChange={(e) => setCandidateIdPath(e.target.value)} hint="문자열 ID 배열이면 비워 두세요. 기존 locator 배열은 아래 매핑도 비워 두세요." />
        <label htmlFor="ext-id-map">외부 후보 ID → 검수된 원문 위치 (선택 JSON)</label>
        <textarea id="ext-id-map" className="input" rows={4} value={candidateMap} onChange={(e) => setCandidateMap(e.target.value)} placeholder={'{"external-1":{"document_id":"doc_...","revision_id":"rev_...","page":null,"char_start":0,"char_end":100}}'} />
        <p className="field__hint">외부 후보 ID가 실제 가리키는 정확한 원문 범위를 연결하세요. 모르는 ID는 자동 추측하지 않아요. 문서 단위와 청크 단위 평가는 구분해야 해요.</p>
        <Button disabled={!name.trim() || !url.trim() || create.isPending} onClick={() => create.mutate()}>연결 저장</Button>
        {create.isError && <Notice tone="err">{errorMessage(create.error)}</Notice>}
      </Card>
      <Card title="연결 테스트 및 HTTP 평가">
        {list.isError && <Notice tone="err">{errorMessage(list.error)}</Notice>}
        <SelectField id="ext-connection" label="저장된 연결" value={connection?.id ?? ""} onChange={(e) => { setCid(e.target.value); reset(); test.reset(); }} options={(list.data ?? []).map((c) => ({ value: c.id, label: c.config.name }))} />
        <TextField id="ext-sample" label="테스트 질문" value={question} onChange={(e) => { setQuestion(e.target.value); reset(); }} />
        <Checkbox id="ext-transfer" label="선택한 외부 서버로 질문을 전송하는 데 동의해요" checked={transfer} onChange={(e) => setTransfer(e.target.checked)} />
        <Checkbox id="ext-free" label="이 엔드포인트 호출에 비용이 발생하지 않음을 확인했어요" checked={free} onChange={(e) => setFree(e.target.checked)} />
        <Button disabled={!connection || !question.trim() || !transfer || !free || test.isPending} onClick={() => test.mutate()}>다시 테스트</Button>
        {test.isError && <Notice tone="err">{errorMessage(test.error)}</Notice>}
        {test.data && <p>연결·매핑 성공 · {test.data.latency_ms.toFixed(0)}ms · {test.data.mapped.answer ?? "답변 미지원"}</p>}
        {connection?.capability && <table className="table"><thead><tr><th>Capability</th><th>지원 여부</th></tr></thead><tbody>{Object.entries(connection.capability).map(([key, value]) => <tr key={key}><td>{labels[key] ?? key}</td><td>{value ? "지원" : "N/A"}</td></tr>)}</tbody></table>}
        <SelectField id="ext-dataset" label="평가셋(잠긴 dev)" value={dataset} disabled={!!repeatId} onChange={(e) => { setDid(e.target.value); reset(); }} options={frozen.map((d) => ({ value: d.id, label: `${d.name} v${d.version} · dev ${d.splits.dev}` }))} />
        <TextField id="ext-k" label="평가 K" type="number" min={1} max={100} value={evalK} disabled={!!repeatId} onChange={e=>{setK(Number(e.target.value));reset();}} />
        <TextField id="ext-version" label="외부 RAG 버전 또는 변경 내역" value={revision} onChange={e=>{setRevision(e.target.value);reset();}} />
        <Button variant="primary" disabled={!connection?.capability || !valid || !transfer || !free || evaluate.isPending} onClick={() => evaluate.mutate()}>HTTP 평가 실행</Button>
        {evaluate.isError && <Notice tone="err">{errorMessage(evaluate.error)}</Notice>}
      </Card>
      <Card title="JSONL로 대신 평가">
        <p>기존 Python RAG나 다른 프로그램을 직접 실행해 결과를 가져오세요. 평가 질문 파일에는 정답과 gold 근거가 들어가지 않아요.</p>
        <Button disabled={!dataset || packet.isPending} onClick={() => packet.mutate(dataset)}>검수된 dev 질문 JSONL 받기</Button>
        {packet.isError && <Notice tone="err">{errorMessage(packet.error)}</Notice>}
        <p>선택한 dev 문항 ID와 응답을 한 줄에 한 객체로 입력하세요. 위 응답 매핑을 사용하며 네트워크 호출은 없어요.</p>
        <p className="field__hint">검수 정답 문자열이 있으면 일치율과 문자 F1을 계산해요. 사실성·의미 정확성은 별도 검토가 필요해요.</p>
        <label htmlFor="ext-result-file">외부 실행 결과 파일 (JSONL, 최대 1MB)</label>
        <input id="ext-result-file" type="file" accept=".jsonl,.ndjson,.txt" disabled={imp.isPending || readingFile} onChange={async (e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          setFileError("");
          setJsonl("");
          e.target.value = "";
          if (file.size > 1000000) { setFileError("결과 파일은 1MB 이하여야 해요."); return; }
          setReadingFile(true);
          try { setJsonl(await file.text()); } catch { setFileError("파일을 읽지 못했어요."); } finally { setReadingFile(false); }
        }} />
        {fileError && <Notice tone="err">{fileError}</Notice>}
        <p className="muted mono">{"{\"case_id\":\"case_...\",\"response\":{\"answer\":\"답변\"}}"}</p>
        <label htmlFor="ext-jsonl">JSONL 결과</label>
        <textarea id="ext-jsonl" className="input" rows={6} value={jsonl} disabled={readingFile || imp.isPending} onChange={(e) => { setJsonl(e.target.value); setFileError(""); }} />
        <Button variant="primary" disabled={!valid || !jsonl.trim() || imp.isPending || readingFile || !!fileError} onClick={() => imp.mutate()}>결과 가져오기·평가</Button>
        {imp.isError && <Notice tone="err">{errorMessage(imp.error)}</Notice>}
      </Card>
      <OfficialScorerPanel pid={pid} />
    </div>
  );
}
