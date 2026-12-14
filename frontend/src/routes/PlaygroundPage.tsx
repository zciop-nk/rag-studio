// P07 Playground · P08 실행 추적 드로어 · P09 비교 모드
import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { api, ApiError, errorMessage, type CompareResult, type QueryResult, type RunRecord } from "../api/client";
import { Badge, Button, Card, Checkbox, EmptyState, Notice, Segmented, SelectField } from "../components/ui";
import { VisualSearchPanel } from "./VisualSearchPanel";
import { Modal } from "../components/Modal";
import type { VersionInfo } from "../features/builder/types";

const ANSWER_STATUS: Record<string, { tone: "ok" | "warn" | "err" | "neutral"; label: string }> = {
  answered: { tone: "ok", label: "근거 있음" },
  abstained: { tone: "warn", label: "보류 — 근거 부족" },
  error: { tone: "err", label: "생성 오류" },
};

type QueryInput = { question: string; mode: "retrieve" | "answer"; version_id?: string; history: string[]; use_reviewed_graph?: boolean };
type CostAsk = { message: string; estimate?: number; remaining?: number; input: QueryInput };

export function PlaygroundPage() {
  const { pid = "" } = useParams();
  return <ProjectPlayground key={pid} pid={pid} />;
}

function ProjectPlayground({ pid }: { pid: string }) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [useHistory, setUseHistory] = useState(false);
  const [retrieveOnly, setRetrieveOnly] = useState(false);
  const [reviewedGraph,setReviewedGraph]=useState(false);
  const [mode, setMode] = useState<"single" | "compare">("single");
  const [versionId, setVersionId] = useState("");
  const [compareIds, setCompareIds] = useState<[string, string]>(["", ""]);
  const [result, setResult] = useState<QueryResult | null>(null);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [selectedCite, setSelectedCite] = useState<string | null>(null);
  const [trace, setTrace] = useState<QueryResult | null>(null);
  const [costAsk, setCostAsk] = useState<CostAsk | null>(null);
  const [failure, setFailure] = useState<ApiError | null>(null);

  const submitting = useRef(false);
  const versions = useQuery({ queryKey: ["versions", pid], queryFn: () => api.get<VersionInfo[]>(`/projects/${pid}/pipelines/default/versions`) });
  const run = useMutation({
    mutationFn: ({ input, confirm }: { input: QueryInput; confirm: boolean }) =>
      api.post<QueryResult>(`/projects/${pid}/query`, { ...input, confirm_cost: confirm }),
    onMutate: () => {
      setFailure(null);
      setResult(null);
      setSelectedCite(null);
      setTrace(null);
      setCostAsk(null);
    },
    onSuccess: (r) => {
      setResult(r);
      setHistory((old) => [...old, r.run.question].slice(-5));
      setCostAsk(null);
    },
    onSettled: () => { submitting.current = false; },
    onError: (e, variables) => {
      if (e instanceof ApiError && e.body.code === "COST_CONFIRM_REQUIRED") {
        const d = (e.body.details ?? {}) as { estimate?: number; remaining?: number };
        setCostAsk({ message: e.body.message, estimate: d.estimate, remaining: d.remaining, input: variables.input });
      } else if (e instanceof ApiError) setFailure(e);
      else setFailure(new ApiError(0, { code: "NETWORK", message: errorMessage(e), retryable: true, request_id: "-" }));
    },
  });
  const cmp = useMutation({
    mutationFn: () => api.post<CompareResult>(`/projects/${pid}/query:compare`, { question, version_ids: compareIds, mode: retrieveOnly ? "retrieve" : "answer", history: useHistory ? history : [] }),
    onMutate: () => { setFailure(null); setCompare(null); setTrace(null); },
    onSettled: () => { submitting.current = false; },
    onSuccess: setCompare,
    onError: (e) => setFailure(e instanceof ApiError ? e : new ApiError(0, { code: "NETWORK", message: errorMessage(e), retryable: true, request_id: "-" })),
  });

  const versionOptions = [{ value: "", label: "활성 버전(없으면 초안)" }, ...(versions.data ?? []).map((v) => ({ value: v.id, label: `v${v.seq}${v.active ? " · 활성" : ""}` }))];
  const submit = () => {
    if (submitting.current || !question.trim() || run.isPending || cmp.isPending || versions.isError || costAsk) return;
    submitting.current = true;
    if (mode === "compare") cmp.mutate();
    else run.mutate({ input: { question, mode: retrieveOnly ? "retrieve" : "answer", version_id: versionId || undefined, history: useHistory ? [...history] : [], use_reviewed_graph: reviewedGraph }, confirm: false });
  };

  return (
    <div className="page page--wide">
      <header className="page__head">
        <div>
          <h1 className="page__title">Playground</h1>
          <p className="page__sub">질문을 실제 구성으로 실행하고, 답의 근거를 원문에서 확인해요. 모든 실행은 기록으로 남아요.</p>
        </div>
        <Segmented<"single" | "compare">
          label="보기"
          value={mode}
          onChange={setMode}
          options={[
            { value: "single", label: "하나로 실행" },
            { value: "compare", label: "두 구성 비교" },
          ]}
        />
      </header>

      {versions.isError && <Notice tone="err">{errorMessage(versions.error)} <Button size="sm" onClick={() => void versions.refetch()}>구성 다시 불러오기</Button></Notice>}
      <Card>
        <form
          className="row console"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <input className="input console__q" aria-label="질문" placeholder="예: 연차 휴가는 1년에 며칠인가요?" value={question} onChange={(e) => setQuestion(e.target.value)} />
          <Button type="submit" variant="primary" disabled={!question.trim() || run.isPending || cmp.isPending || versions.isError || !!costAsk}>
            {run.isPending || cmp.isPending ? "실행 중…" : "실행"}
          </Button>
        </form>
        <div className="row wrap">
          {mode === "single" ? (
            <SelectField id="pg-version" label="구성" value={versionId} onChange={(e) => setVersionId(e.target.value)} options={versionOptions} />
          ) : (
            <>
              <SelectField id="pg-a" label="A" value={compareIds[0]} onChange={(e) => setCompareIds([e.target.value, compareIds[1]])} options={[{ value: "", label: "버전 선택" }, ...versionOptions.slice(1)]} />
              <SelectField id="pg-b" label="B" value={compareIds[1]} onChange={(e) => setCompareIds([compareIds[0], e.target.value])} options={[{ value: "", label: "버전 선택" }, ...versionOptions.slice(1)]} />
            </>
          )}
          <Checkbox id="pg-history" label="이전 질문 맥락 사용" checked={useHistory} disabled={run.isPending || cmp.isPending || !!costAsk} onChange={(e) => setUseHistory(e.target.checked)} />
          <Button size="sm" disabled={!history.length || run.isPending || cmp.isPending || !!costAsk} onClick={() => setHistory([])}>대화 이력 초기화</Button>
          {mode==="single"&&<Checkbox id="pg-reviewed-graph" label="검토 승인한 의미 그래프 결합 (실험)" checked={reviewedGraph} disabled={run.isPending||!!costAsk} onChange={e=>setReviewedGraph(e.target.checked)}/>}
          <Checkbox id="pg-retrieve" label="검색만(생성 생략)" checked={retrieveOnly} onChange={(e) => setRetrieveOnly(e.target.checked)} />
        </div>
        {useHistory && <p className="muted">이전 질문 {history.length}개 · 맥락 노드에서 재작성에 사용해요. 생성 모델에 재작성된 질문이 전달될 수 있어요. 이전 답변은 사용하지 않아요.</p>}
      </Card>

      {(run.isPending || cmp.isPending) && <p role="status">실행 중이에요…</p>}
      {failure && <FailureNotice e={failure} pid={pid} />}

      {mode === "single" && result && (
        <div className="grid-2">
          <AnswerCard pid={pid} r={result} selected={selectedCite} onCite={setSelectedCite} onTrace={() => setTrace(result)} />
          <EvidencePanel r={result} selected={selectedCite} pid={pid} />
        </div>
      )}
      {mode === "single" && !result && !failure && !run.isPending && !costAsk && (
        <Card>
          <EmptyState title="질문을 입력해 실행하세요" body="Builder에서 색인을 만든 구성으로 실행해요. 답이 없으면 지어내지 않고 보류해요." />
        </Card>
      )}

      {mode === "compare" && compare && (
        <>
          {compare.warning && <Notice tone="warn">{compare.warning}</Notice>}
          <p className="muted">
            고정 조건: 같은 질문 · {compare.same_snapshot ? "같은 스냅샷" : "스냅샷 다름"} · 캐시 없음 · 묶음 {compare.group_id}
          </p>
          <div className="grid-cols-2">
            {compare.results.map((res, i) => (
              <div key={i}>
                <h2 className="section-title">{i === 0 ? "A" : "B"}</h2>
                {res.ok ? (
                  <AnswerCard pid={pid} r={res} selected={null} onCite={() => {}} onTrace={() => setTrace(res)} />
                ) : (
                  <Notice tone="err">
                    {res.error.message} ({res.error.code})
                  </Notice>
                )}
              </div>
            ))}
          </div>
        </>
      )}

      <VisualSearchPanel key={pid} pid={pid} />
      <TraceDrawer r={trace} onClose={() => setTrace(null)} />
      <Modal
        open={!!costAsk}
        onOpenChange={(o) => !o && setCostAsk(null)}
        title="비용이 드는 호출이에요"
        description={costAsk?.message}
        footer={
          <>
            <Button variant="ghost" onClick={() => setCostAsk(null)}>
              취소
            </Button>
            <Button onClick={() => { setCostAsk(null); setRetrieveOnly(true); }}>검색만 실행으로 바꾸기</Button>
            <Button variant="primary" disabled={run.isPending || !costAsk} onClick={() => { if (!costAsk || submitting.current) return; submitting.current = true; run.mutate({ input: costAsk.input, confirm: true }); }}>
              약 {costAsk?.estimate?.toLocaleString("ko-KR") ?? "—"}원 쓰고 실행
            </Button>
          </>
        }
      >
        <p className="muted">추정값이에요. 실제 비용은 제공자가 돌려준 토큰 수로 기록해요. 남은 한도 {costAsk?.remaining?.toLocaleString("ko-KR") ?? "—"}원.</p>
      </Modal>
    </div>
  );
}

function FailureNotice({ e, pid }: { e: ApiError; pid: string }) {
  const code = e.body.code;
  const next =
    code === "INDEX_REQUIRED" ? <Link to={`/projects/${pid}/builder`}>Builder에서 색인 만들기</Link> :
    code === "BUDGET_ZERO" || code === "BUDGET_EXCEEDED" ? <Link to="/settings/budget">비용 한도 보기</Link> :
    code === "EXTERNAL_BLOCKED" ? <Link to="/settings/security">외부 전송 설정</Link> :
    code === "PRICE_UNKNOWN" ? <Link to="/settings/models">단가 입력</Link> : null;
  return (
    <Notice tone="err">
      {e.body.message} <span className="mono">({code})</span> {next}
    </Notice>
  );
}

function AnswerCard({ pid, r, selected, onCite, onTrace }: { pid: string; r: QueryResult; selected: string | null; onCite: (id: string) => void; onTrace: () => void }) {
  const run: RunRecord = r.run;
  const st = run.answer_status ? ANSWER_STATUS[run.answer_status] : null;
  return (
    <Card
      title="답"
      actions={
        <>
          {st ? <Badge tone={st.tone}>{st.label}</Badge> : <Badge>검색만</Badge>}
          <Button size="sm" onClick={onTrace}>
            실행 추적
          </Button>
        </>
      }
    >
      <p className="muted">{run.question}</p>
      {r.notes.filter(n=>n.kind==="reviewed_graph").map((n,i)=><Notice key={`graph-${i}`} tone="warn">실험 그래프 결합 · 검토 관계 {Number(n.matched??0)}개 · 관계 승인 및 원문 일치가 정답률을 보장하지 않아요.</Notice>)}
      {r.notes.filter((n) => n.kind === "temporal").map((n, i) => {
        const overlaps = Array.isArray(n.potential_conflicts) ? n.potential_conflicts as { subject: string; revisions: string[]; overlap_from: string; overlap_to: string }[] : [];
        const numbers = Array.isArray(n.numeric_conflicts) ? n.numeric_conflicts as { fact: string; unit: string; values: number[]; revisions: string[] }[] : [];
        return <div key={i}>
          {typeof n.warning === "string" && <Notice tone="warn">{n.warning}</Notice>}
          {n.conflict_check_skipped === true && <Notice tone="warn">검사 대상 문서가 많아 유효기간 충돌 검사를 생략했어요. 충돌이 없다는 뜻은 아니에요.</Notice>}
          {n.conflict_output_truncated === true && <Notice tone="warn">충돌 경고 일부만 표시했어요. 원문과 적용 기간을 추가 확인하세요.</Notice>}
          {overlaps.length > 0 && <Notice tone="warn">
            <strong>같은 주제의 문서 유효기간이 겹쳐요.</strong>
            <p>내용이 서로 모순된다는 뜻은 아니에요. 적용할 문서 버전과 원문을 확인하세요.</p>
            <ul>{overlaps.map((o, j) => <li key={j}>{o.subject} · {o.overlap_from} ~ {o.overlap_to} · 리비전 {o.revisions.join(" / ")}</li>)}</ul>
          </Notice>}
          {numbers.length > 0 && <Notice tone="warn">
            <strong>같은 적용 기간에 등록한 수치가 달라요.</strong>
            <p>직접 등록된 수치 비교예요. 원문을 확인하기 전에는 어느 값이 맞는지 확정하지 마세요.</p>
            <ul>{numbers.map((o, j) => <li key={j}>{o.fact}: {o.values[0]}{o.unit} / {o.values[1]}{o.unit} · 리비전 {o.revisions.join(" / ")}</li>)}</ul>
          </Notice>}
        </div>;
      })}
      {r.notes.filter((n) => n.kind === "evidence_graph").map((n, i) => <GraphPaths key={i} note={n} pid={pid} />)}
      {r.notes.filter((n) => ["context", "temporal", "reasoning_steps"].includes(String(n.kind)) || n.experimental === true).map((n, i) => <details key={i}><summary>{n.kind === "context" ? "질문 재작성" : n.kind === "temporal" ? "시간 조건·버전 겹침" : n.kind === "evidence_graph" ? "근거 관계 경로·원문 위치" : "추가 검색 과정"} · 실험적</summary><pre className="mono" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(n, null, 2)}</pre></details>)}
      {run.answer && <p className="answer">{run.answer}</p>}
      {run.answer_status === "abstained" && <p>근거 문서에서 답을 찾지 못해 보류했어요 — 지어내지 않았어요. 질문을 바꾸거나 자료를 추가해 보세요.</p>}
      {run.answer_status === "error" && run.error && (
        <Notice tone="err">
          {run.error.message} <span className="mono">({run.error.code})</span>
        </Notice>
      )}
      {run.citations.length > 0 && (
        <div className="row wrap" aria-label="인용">
          {run.citations.map((c, i) => (
            <button key={c.id} type="button" className={`cite ${selected === c.chunk_id ? "is-selected" : ""}`} onClick={() => onCite(c.chunk_id)}>
              [{i + 1}] {c.locator.page ? `${c.locator.page}쪽` : "원문"}
            </button>
          ))}
        </div>
      )}
      <p className="muted mono">
        {run.run_id} · {run.target} · {run.latency_ms?.toFixed(0) ?? "—"} ms · 비용 {run.cost === null ? "0원(유료 호출 없음)" : `${run.cost.toLocaleString("ko-KR")}원${run.cost_is_estimate ? "(추정)" : ""}`}
      </p>
    </Card>
  );
}

type GraphLocator = { document_id: string; revision_id: string; page?: number | null; char_start: number; char_end: number };
type GraphEdge = { source: string; target: string; text: string; relation: string; source_locator?: GraphLocator; target_locator?: GraphLocator };
type GraphPath = { target: string; edges: GraphEdge[] };

function GraphSourceLink({ pid, loc, label }: { pid: string; loc?: GraphLocator; label: string }) {
  if (!loc) return <span className="muted">원문 위치 미확인</span>;
  const href = `/projects/${pid}/sources/${loc.document_id}/review?rev=${encodeURIComponent(loc.revision_id)}${loc.page ? `&page=${loc.page}` : ""}&start=${loc.char_start}&end=${loc.char_end}`;
  return <Link to={href}>{label} · {loc.page ? `${loc.page}쪽 · ` : ""}{loc.char_start}–{loc.char_end}자</Link>;
}

function GraphPaths({ note, pid }: { note: Record<string, unknown>; pid: string }) {
  const paths = Array.isArray(note.paths) ? note.paths as GraphPath[] : [];
  return <div className="stack" aria-label="근거 관계 경로">
    <Notice><strong>근거 관계 검색 · 실험 기능</strong><p>{paths.length}개 추가 근거 · 문서에서 확인한 제목 언급 또는 명시 참조예요. 의미 관계나 사실 자체가 검증됐다는 뜻은 아니에요.</p></Notice>
    {note.index_mode === "persisted" && <p className="muted">저장된 문서 관계 색인 · {String(note.edge_count ?? 0)}개 관계</p>}
    {paths.map((path, i) => <div key={i} className="stack">
      <strong>경로 {i + 1} · {path.edges.length}단계</strong>
      <ol>{path.edges.map((edge, j) => <li key={j}>
        <p><strong>{edge.text}</strong> · {edge.relation === "explicit_reference" ? "명시 참조" : "제목 언급"}</p>
        <div className="row wrap"><GraphSourceLink pid={pid} loc={edge.source_locator} label="참조 문장 원문" /><GraphSourceLink pid={pid} loc={edge.target_locator} label="연결 문서 원문" /></div>
      </li>)}</ol>
    </div>)}
  </div>;
}

function EvidencePanel({ r, selected, pid }: { r: QueryResult; selected: string | null; pid: string }) {
  const last = r.run.stages.at(-1);
  const cited = new Set(r.run.citations.map((c) => c.chunk_id));
  return (
    <Card title={r.mode === "retrieve" ? "검색 결과" : "근거"}>
      <ol className="result-list" aria-label="근거 후보">
        {(last?.candidates ?? []).map((c) => {
          const cite = r.run.citations.find((x) => x.chunk_id === c.chunk_id);
          return (
            <li key={c.chunk_id} className={selected === c.chunk_id ? "is-selected" : ""}>
              <span className="row">
                <Badge>#{c.rank}</Badge>
                {cited.has(c.chunk_id) && <Badge tone="ok">인용됨</Badge>}
                {cite && (
                  <Link to={`/projects/${pid}/sources/${cite.locator.document_id}/review?rev=${cite.locator.revision_id}${cite.locator.page ? `&page=${cite.locator.page}` : ""}`}>원문에서 보기</Link>
                )}
              </span>
              <p className={`result-text ${selected === c.chunk_id ? "evidence" : ""}`}>{r.texts[c.chunk_id] ?? "—"}</p>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}

function TraceDrawer({ r, onClose }: { r: QueryResult | null; onClose: () => void }) {
  const [json, setJson] = useState(false);
  return (
    <Dialog.Root open={!!r} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="modal__overlay" />
        <Dialog.Content className="drawer" aria-describedby={undefined}>
          <Dialog.Title className="modal__title">실행 추적</Dialog.Title>
          {r && (
            <>
              <dl className="kv">
                <dt>run</dt>
                <dd className="mono">{r.run.run_id}</dd>
                <dt>구성</dt>
                <dd className="mono">{r.run.target}</dd>
                <dt>config hash</dt>
                <dd className="mono">{r.run.config_hash.slice(0, 16)}…</dd>
                <dt>스냅샷·색인</dt>
                <dd className="mono">
                  {r.snapshot_id} · {r.index_id}
                </dd>
              </dl>
              <Segmented<"stages" | "json"> label="보기" value={json ? "json" : "stages"} onChange={(v) => setJson(v === "json")} options={[{ value: "stages", label: "단계" }, { value: "json", label: "원시 JSON" }]} />
              {json ? (
                <pre className="json">{JSON.stringify(r.run, null, 1)}</pre>
              ) : (
                <ol className="stage-list" aria-label="실행 단계">
                  {r.run.stages.map((st) => (
                    <li key={st.name} className="stage">
                      <div className="row">
                        <strong>{st.name}</strong>
                        <span className="muted">
                          후보 {st.candidates.length}개 · {st.latency_ms.toFixed(1)} ms
                        </span>
                      </div>
                      <table className="table">
                        <thead>
                          <tr>
                            <th>순위</th>
                            <th>점수</th>
                            <th>청크</th>
                          </tr>
                        </thead>
                        <tbody>
                          {st.candidates.slice(0, 10).map((c) => (
                            <tr key={c.chunk_id}>
                              <td>{c.rank}</td>
                              <td className="mono">
                                {c.score_type} {c.score.toFixed(4)}
                              </td>
                              <td className="muted">{(r.texts[c.chunk_id] ?? c.chunk_id).slice(0, 60)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </li>
                  ))}
                </ol>
              )}
              <div className="modal__footer">
                <Dialog.Close asChild>
                  <Button>닫기</Button>
                </Dialog.Close>
              </div>
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
