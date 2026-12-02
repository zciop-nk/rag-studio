// P10 평가셋: 검수 진행 · split 현황 · 경고(근거 없음·중복 의심) · 질문 표
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type DatasetInfo, type EvalCaseItem, type ImportResult, type LeakReport } from "../api/client";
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
                  질문 자동 생성
                </Button>
                <Button size="sm" onClick={() => setImportOpen(true)} disabled={!ds || ds.frozen}>
                  CSV·JSONL 가져오기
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

      {ds && <ImportModal open={importOpen} onOpenChange={setImportOpen} pid={pid} did={did} onDone={refresh} />}
    </div>
  );
}

function ImportModal({ open, onOpenChange, pid, did, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; pid: string; did: string; onDone: () => void }) {
  const [format, setFormat] = useState<"csv" | "jsonl">("csv");
  const [text, setText] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<ImportResult>(`/projects/${pid}/datasets/${did}${body.sample ? ":import-sample" : ":import"}`, body.sample ? {} : body),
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
        onOpenChange(o);
        if (!o) setResult(null);
      }}
      title="질문 가져오기"
      description="질문 열은 필수예요. 근거는 문서 이름 + 인용문(gold_doc·gold_quote)을 주면 원문 위치로 바꿔 저장해요."
      footer={
        <>
          <Button onClick={() => run.mutate({ sample: true })} disabled={run.isPending}>
            샘플 질문 20개
          </Button>
          <Button variant="primary" onClick={() => run.mutate({ format, text })} disabled={!text.trim() || run.isPending}>
            가져오기
          </Button>
        </>
      }
    >
      <Segmented<"csv" | "jsonl">
        label="형식"
        value={format}
        onChange={setFormat}
        options={[
          { value: "csv", label: "CSV" },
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
          placeholder={format === "csv" ? "question,answerable,type,gold_doc,gold_quote" : '{"question": "...", "gold_quotes": [{"doc": "...", "quote": "..."}]}'}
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
