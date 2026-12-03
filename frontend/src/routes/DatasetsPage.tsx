// P10 평가셋: 검수 진행 · split 현황 · 경고(근거 없음·중복 의심) · 질문 표
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiUpload, errorMessage, type DatasetInfo, type EvalCaseItem, type ImportResult, type LeakReport } from "../api/client";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Notice, Segmented, SelectField, Spinner, TextField, type Tone } from "../components/ui";

type Filter = "all" | "draft" | "no_gold" | "excluded";

export const QTYPE_LABEL: Record<string, string> = {
  fact: "사실",
  fact_en: "사실(영어)",
  comparison: "비교",
  temporal: "시간 비교",
  table: "표",
  multi_hop: "복합",
  reasoning: "추론",
  conflict: "충돌",
  cross_lingual: "다국어",
  unanswerable: "답 없음",
  cloze: "빈칸(자동)",
  procedure: "절차",
  context: "맥락",
};
export const ORIGIN_LABEL = { human: "사람 작성", generated: "자동 생성", imported: "가져옴" } as const;

export function reviewBadge(c: EvalCaseItem): { tone: Tone; label: string } {
  if (c.review_status === "excluded") return { tone: "neutral", label: "제외" };
  if (c.review_status === "reviewed") return { tone: "ok", label: "검수 완료" };
  if (c.answerable && c.gold_locators.length === 0) return { tone: "warn", label: "근거 없음" };
  return { tone: "progress", label: c.origin === "generated" ? "자동 생성 · 미검수" : "미검수" };
}

export function DatasetsPage() {
  const { pid = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [filter, setFilter] = useState<Filter>("all");
  const [importOpen, setImportOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [newName, setNewName] = useState("기준 평가셋");

  const datasets = useQuery({ queryKey: ["datasets", pid], queryFn: () => api.get<DatasetInfo[]>(`/projects/${pid}/datasets`) });
  const list = datasets.data ?? [];
  const did = params.get("ds") ?? list.find((d) => !d.frozen)?.id ?? list[0]?.id ?? "";
  const ds = list.find((d) => d.id === did);
  const cases = useQuery({
    queryKey: ["cases", pid, did],
    enabled: !!did,
    queryFn: () => api.get<EvalCaseItem[]>(`/projects/${pid}/datasets/${did}/cases`),
  });
  const leaks = useQuery({
    queryKey: ["leaks", pid, did],
    enabled: !!did,
    queryFn: () => api.get<LeakReport>(`/projects/${pid}/datasets/${did}/leaks`),
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["datasets", pid] });
    qc.invalidateQueries({ queryKey: ["cases", pid] });
    qc.invalidateQueries({ queryKey: ["leaks", pid] });
  };
  const onErr = (e: unknown) => toast({ tone: "err", message: errorMessage(e) });

  const create = useMutation({
    mutationFn: () => api.post<DatasetInfo>(`/projects/${pid}/datasets`, { name: newName }),
    onSuccess: (d) => {
      refresh();
      setParams({ ds: d.id });
    },
    onError: onErr,
  });
  const addCase = useMutation({
    mutationFn: () => api.post<EvalCaseItem>(`/projects/${pid}/datasets/${did}/cases`, { question: "새 질문" }),
    onSuccess: (c) => {
      refresh();
      nav(`/projects/${pid}/datasets/${did}/cases/${c.id}`);
    },
    onError: onErr,
  });
  const generate = useMutation({
    mutationFn: () => api.post<{ added: number }>(`/projects/${pid}/datasets/${did}:generate`, { count: 10 }),
    onSuccess: (r) => {
      refresh();
      toast({ tone: "ok", message: `질문 후보 ${r.added}개를 만들었어요 — 검수해야 평가에 들어가요` });
    },
    onError: onErr,
  });
  const split = useMutation({
    mutationFn: () => api.post<Record<string, number>>(`/projects/${pid}/datasets/${did}:split`),
    onSuccess: (r) => {
      refresh();
      toast({ tone: "ok", message: `검수 완료 문항을 나눴어요 — train ${r.train} · dev ${r.dev} · test ${r.test}` });
    },
    onError: onErr,
  });
  const freeze = useMutation({
    mutationFn: () => api.post<{ frozen: DatasetInfo; next: DatasetInfo }>(`/projects/${pid}/datasets/${did}:freeze`),
    onSuccess: (r) => {
      refresh();
      setParams({ ds: r.next.id });
      toast({ tone: "ok", message: `v${r.frozen.version}을 잠갔어요. 이제 v${r.next.version}에서 고칠 수 있어요` });
    },
    onError: onErr,
  });

  const all = cases.data ?? [];
  const counts = {
      draft: all.filter((c) => c.review_status === "draft").length,
      no_gold: all.filter((c) => c.answerable && c.gold_locators.length === 0 && c.review_status !== "excluded").length,
      excluded: all.filter((c) => c.review_status === "excluded").length,
    };
  const shown = all.filter((c) =>
    filter === "all"
      ? true
      : filter === "no_gold"
        ? c.answerable && c.gold_locators.length === 0 && c.review_status !== "excluded"
        : c.review_status === filter,
  );
  const bySeq = Object.fromEntries(all.map((c) => [c.id, c.seq]));

  if (datasets.isLoading) return <div className="page"><Spinner /></div>;
  if (datasets.isError) return <div className="page"><Notice tone="err">{errorMessage(datasets.error)}</Notice></div>;

  return (
    <div className="page page--wide">
      <header className="page__head">
        <div>
          <h1 className="page__title">평가셋</h1>
          <p className="page__sub">질문·정답 근거·답변 가능 여부를 검수해요. 사람이 확인한 질문만 기준 평가에 들어가요.</p>
        </div>
        {ds && (
          <div className="row">
            <Button onClick={() => freeze.mutate()} disabled={ds.frozen || freeze.isPending}>
              새 버전으로 잠그기
            </Button>
            <Link className="btn btn--secondary btn--md" to={`/projects/${pid}/evaluations?new=1&ds=${did}`}>
              이 평가셋으로 평가
            </Link>
            <Button variant="primary" onClick={() => addCase.mutate()} disabled={ds.frozen || addCase.isPending}>
              ＋ 질문 추가
            </Button>
          </div>
        )}
      </header>

      {list.length === 0 ? (
        <Card>
          <EmptyState
            title="평가셋이 없어요"
            body="평가셋을 만들고 질문을 추가하거나, CSV·JSONL로 가져오거나, 자료에서 질문 후보를 자동으로 만들 수 있어요."
          />
          <div className="row">
            <TextField id="ds-name" label="평가셋 이름" value={newName} onChange={(e) => setNewName(e.target.value)} />
            <Button variant="primary" onClick={() => create.mutate()} disabled={!newName.trim() || create.isPending}>
              평가셋 만들기
            </Button>
          </div>
        </Card>
      ) : (
        <>
          <div className="row wrap ds-summary">
            <SelectField
              id="ds-select"
              label="평가셋"
              value={did}
              onChange={(e) => setParams({ ds: e.target.value })}
              options={list.map((d) => ({ value: d.id, label: `${d.name} · v${d.version}${d.frozen ? " (잠김)" : ""}` }))}
            />
            {ds && (
              <p className="ds-summary__nums" aria-label="검수 진행">
                <strong className="stat">{ds.case_count}</strong> 질문 · <strong className="stat">{ds.review.reviewed}</strong> 검수 완료 ·{" "}
                <strong className="stat">{ds.review.draft}</strong> 남음 <span className="muted">(자동 생성 {ds.generated})</span>
                <span className="muted">
                  {" "}
                  · train {ds.splits.train} · dev {ds.splits.dev} · test {ds.splits.test}
                  {ds.frozen ? " (잠금)" : ""}
                </span>
              </p>
            )}
          </div>

          {ds?.frozen && <Notice tone="neutral">잠긴 버전이에요. 고치려면 평가셋 목록에서 다음 버전을 고르세요.</Notice>}
          {ds?.final_test?.state === "used" && <Notice tone="warn">최종 평가 접수 이력이 있어요. 같은 test는 다시 사용할 수 없어요. {ds.final_test.evaluation_id && <Link to={`/projects/${pid}/evaluations/${ds.final_test.evaluation_id}`}>최종 평가 보기</Link>}</Notice>}
          {ds?.final_test?.state === "exposed" && <Notice tone="warn">이전 평가에 사용된 질문이 test에 포함되어 있어요. 새로운 test 세트를 만드세요.</Notice>}
          {ds?.final_test?.state === "ready" && <Notice tone="neutral">최종 평가에 한 번만 사용할 수 있는 test예요.</Notice>}
          {ds?.final_test?.state === "unfrozen" && <Notice tone="neutral">최종 평가 전 평가셋 버전을 잠그세요. 일반 평가에서는 test를 제외해요.</Notice>}

          <Card
            title="질문"
            actions={
              <div className="row wrap">
                <Segmented<Filter>
                  label="검수 상태 필터"
                  value={filter}
                  onChange={setFilter}
                  options={[
                    { value: "all", label: `전체 ${all.length}` },
                    { value: "draft", label: `검수 필요 ${counts.draft}` },
                    { value: "no_gold", label: `근거 없음 ${counts.no_gold}` },
                    { value: "excluded", label: `제외 ${counts.excluded}` },
                  ]}
                />
                <Button size="sm" onClick={() => generate.mutate()} disabled={!ds || ds.frozen || generate.isPending}>
                  빈칸형 자동 생성
                </Button>
                <Button size="sm" onClick={() => setAiOpen(true)} disabled={!ds || ds.frozen}>목적별 AI 질문 생성</Button>
                <Button size="sm" onClick={() => setImportOpen(true)} disabled={!ds || ds.frozen}>
                  질문 가져오기
                </Button>
                <Button size="sm" onClick={() => split.mutate()} disabled={!ds || ds.frozen || split.isPending}>
                  split 나누기
                </Button>
              </div>
            }
          >
            {cases.isLoading ? (
              <Spinner />
            ) : shown.length === 0 ? (
              <EmptyState title="이 조건의 질문이 없어요" body="질문을 추가하거나 가져오세요." />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>질문</th>
                    <th>유형</th>
                    <th>근거</th>
                    <th>출처</th>
                    <th>상태</th>
                    <th>split</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((c) => {
                    const b = reviewBadge(c);
                    const to = `/projects/${pid}/datasets/${did}/cases/${c.id}`;
                    return (
                      <tr key={c.id} onClick={() => nav(to)}>
                        <td className="mono">Q-{String(c.seq).padStart(3, "0")}</td>
                        <td>
                          <Link to={to} onClick={(e) => e.stopPropagation()}>
                            {c.question}
                          </Link>
                        </td>
                        <td>{c.qtype ? (QTYPE_LABEL[c.qtype] ?? c.qtype) : "—"}</td>
                        <td>{c.answerable ? c.gold_locators.length || "—" : "답 없음"}</td>
                        <td className="muted">{ORIGIN_LABEL[c.origin]}</td>
                        <td>
                          <Badge tone={b.tone}>{b.label}</Badge>
                        </td>
                        <td className="muted">{c.split ?? "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Card>

          {leaks.data && leaks.data.leaks > 0 && (
            <Notice tone="warn">
              split 누수 {leaks.data.leaks}건:{" "}
              {leaks.data.similar_across_splits
                .map((p) => `Q-${String(bySeq[p.a]).padStart(3, "0")}과 Q-${String(bySeq[p.b]).padStart(3, "0")}가 거의 같은 질문인데 ${p.splits.join("·")}에 나뉘어 있어요`)
                .concat(Object.entries(leaks.data.group_leaks).map(([g, s]) => `대화 그룹 ${g}가 ${s.join("·")}에 나뉘어 있어요`))
                .join(" / ")}
              . ‘split 나누기’를 다시 실행하세요.
            </Notice>
          )}
        </>
      )}

      {ds && <AIQuestionModal key={did} open={aiOpen} onOpenChange={setAiOpen} pid={pid} did={did} onDone={refresh} />}
      {ds && <ImportModal key={did} open={importOpen} onOpenChange={setImportOpen} pid={pid} did={did} onDone={refresh} />}
    </div>
  );
}

function ImportModal({ open, onOpenChange, pid, did, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; pid: string; did: string; onDone: () => void }) {
  const [format, setFormat] = useState<"text" | "csv" | "jsonl" | "json">("text");
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useMutation({
    mutationFn: (body: Record<string, unknown>) => {
      const base = `/projects/${pid}/datasets/${did}`;
      if (body.sample) return api.post<ImportResult>(base + ":import-sample", {});
      if (file) {
        const form = new FormData(); form.append("file", file);
        return apiUpload<ImportResult>(base + ":import-question-file", form);
      }
      return api.post<ImportResult>(base + ":import-questions", body);
    },
    onSuccess: (r) => {
      setResult(r);
      setError(null);
      onDone();
    },
    onError: (e) => setError(errorMessage(e)),
  });
  return (
    <Modal
      open={open}
      onOpenChange={(o) => {
        if (run.isPending) return;
        onOpenChange(o);
        if (!o) { setResult(null); setFile(null); setError(null); }
      }}
      title="질문 가져오기"
      description="일반 질문은 한 줄에 하나씩 입력하세요. 원본 파일 또는 표준 형식도 가져올 수 있어요. 문서의 제목과 줄바꿈, 정답·근거는 검수하세요."
      footer={
        <>
          <Button onClick={() => run.mutate({ sample: true })} disabled={run.isPending}>
            샘플 질문 20개
          </Button>
          <Button variant="primary" onClick={() => run.mutate({ format, text })} disabled={(!file && !text.trim()) || run.isPending}>
            가져오기
          </Button>
        </>
      }
    >
      <label htmlFor="question-source-file">질문 원본 파일 (선택, 5MB)</label>
      <input id="question-source-file" type="file" accept=".txt,.md,.pdf,.docx,.csv,.json,.jsonl" disabled={run.isPending} onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      {file && <div className="row"><p className="field__hint">{file.name}</p><Button disabled={run.isPending} onClick={() => setFile(null)}>파일 선택 해제</Button></div>}
      <Segmented<"text" | "csv" | "jsonl" | "json">
        label="형식"
        value={format}
        onChange={setFormat}
        options={[
          { value: "text", label: "일반 질문" },
          { value: "csv", label: "CSV" },
          { value: "json", label: "JSON" },
          { value: "jsonl", label: "JSONL" },
        ]}
      />
      <div className="field">
        <label className="field__label" htmlFor="import-text">
          내용 붙여넣기
        </label>
        <textarea
          id="import-text"
          className="input textarea"
          rows={8}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={!!file || run.isPending}
          placeholder={format === "text" ? "1. 질문 하나\n2. 질문 둘 (한 줄에 한 문항)" : format === "csv" ? "question,answerable,type,gold_doc,gold_quote" : '{"question": "...", "gold_quotes": [{"doc": "...", "quote": "..."}]}'}
        />
      </div>
      {error && <Notice tone="err">{error}</Notice>}
      {result && (
        <Notice tone={result.missing_question_rows || result.unresolved_quotes.length ? "warn" : "ok"}>
          {result.added}개를 추가했어요. 질문 없는 행 {result.missing_question_rows}개는 건너뛰었어요.
          {result.unresolved_quotes.length > 0 && ` 원문에서 찾지 못한 인용문 ${result.unresolved_quotes.length}개 — 해당 질문은 근거 없이 미검수로 들어갔어요.`}
        </Notice>
      )}
    </Modal>
  );
}


const AI_TYPES = ["fact", "procedure", "comparison", "temporal", "table", "multi_hop", "reasoning", "conflict", "context"];
function AIQuestionModal({ open, onOpenChange, pid, did, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; pid: string; did: string; onDone: () => void }) {
  const [purpose, setPurpose] = useState("");
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("qwen2.5:7b");
  const [count, setCount] = useState(10);
  const [types, setTypes] = useState(["fact", "procedure", "comparison", "reasoning"]);
  const [confirm, setConfirm] = useState(false);
  const providers = useQuery({ queryKey: ["question-providers"], enabled: open, queryFn: () => api.get<{ items: { id: string; kind: string; enabled: boolean }[] }>("/settings/providers") });
  const selected = providers.data?.items.find((p) => p.id === provider && p.enabled);
  const paid = selected?.kind !== "ollama";
  const run = useMutation({
    mutationFn: () => api.post<{ added: number; rejected: number; requested: number; by_type: Record<string, number>; sampled_chunks: number; total_chunks: number; cost: number | null }>(`/projects/${pid}/datasets/${did}:generate-ai`, { purpose, provider_id: provider, model, count, types, confirm_cost: confirm }),
    onSuccess: () => { setConfirm(false); onDone(); },
    onError: () => setConfirm(false),
  });
  return <Modal open={open} onOpenChange={(o) => { if (!run.isPending) onOpenChange(o); }} title="목적별 AI 질문 생성" description="등록한 자료의 최신 스냅샷에서 일부 청크를 골라 생성해요. 원문 인용을 대조한 뒤 미검수 문항으로 저장합니다." footer={<Button variant="primary" disabled={run.isPending || !selected || !purpose.trim() || !model.trim() || !types.length || !Number.isInteger(count) || count < 1 || count > 20 || (paid && !confirm)} onClick={() => run.mutate()}>AI 문항 생성</Button>}>
    <label htmlFor="ai-question-purpose">RAG 목적 및 평가 요구사항</label>
    <textarea id="ai-question-purpose" className="input" rows={4} maxLength={3000} value={purpose} disabled={run.isPending} onChange={(e) => { setPurpose(e.target.value); setConfirm(false); }} />
    <SelectField id="ai-question-provider" label="AI 제공자" value={provider} onChange={(e) => { setProvider(e.target.value); setConfirm(false); }} options={(providers.data?.items ?? []).filter((p) => p.enabled).map((p) => ({ value: p.id, label: p.id }))} />
    {providers.isError && <Notice tone="err">{errorMessage(providers.error)}</Notice>}
    <TextField id="ai-question-model" label="모델 이름" value={model} disabled={run.isPending} onChange={(e) => { setModel(e.target.value); setConfirm(false); }} />
    <TextField id="ai-question-count" label="문항 수 (1~20)" type="number" min={1} max={20} value={count} disabled={run.isPending} onChange={(e) => { setCount(Number(e.target.value)); setConfirm(false); }} />
    <fieldset disabled={run.isPending}><legend>질문 유형</legend><div className="row wrap">{AI_TYPES.map((t) => <label className="checkbox" key={t}><input type="checkbox" checked={types.includes(t)} onChange={(e) => { setTypes((old) => e.target.checked ? [...old, t] : old.filter((v) => v !== t)); setConfirm(false); }} />{QTYPE_LABEL[t]}</label>)}</div></fieldset>
    <p className="field__hint">최대 16개 청크(각 1,500자)를 사용해요. 전체 자료 검토 또는 정답의 사실성 확인을 대신하지 않아요. 먼저 자료 화면에서 스냅샷을 만드세요.</p>
    {paid && <label className="checkbox"><input type="checkbox" checked={confirm} disabled={run.isPending} onChange={(e) => setConfirm(e.target.checked)} />선택한 API에 자료 일부를 전송하고 프로젝트·앱 비용 한도 내에서 호출하는 데 동의해요.</label>}
    {run.isPending && <Spinner label="AI 문항 생성 및 원문 대조 중" />}
    {run.isError && <Notice tone="err">{errorMessage(run.error)}</Notice>}
    {run.data && <Notice tone={run.data.added === run.data.requested ? "ok" : "warn"}>{run.data.requested}개 요청 · {run.data.added}개 추가 · {run.data.rejected}개 검증 탈락 · 청크 {run.data.sampled_chunks}/{run.data.total_chunks} · {Object.entries(run.data.by_type).map(([t, n]) => `${QTYPE_LABEL[t]} ${n}개`).join(" · ")}. 모두 미검수예요.</Notice>}
  </Modal>;
}
