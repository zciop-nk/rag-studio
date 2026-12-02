// P04 Builder · 파이프라인 캔버스(가이드 모드) + P05 인스펙터 + 시험 실행 콘솔
import { useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Background, Controls, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api, ApiError, errorMessage, type JobInfo } from "../api/client";
import { Badge, Button, Card, EmptyState, Notice, SelectField, Spinner } from "../components/ui";
import { useToast } from "../components/Toast";
import { Inspector } from "../features/builder/Inspector";
import { RecommendationWizard } from "../features/learning/Learning";
import { layout, toggleReasoning, type ReasoningKind, type Draft, type DryRun, type NodeTypeInfo, type Spec, type VersionInfo } from "../features/builder/types";

export function BuilderPage() {
  const { pid = "" } = useParams();
  const qc = useQueryClient();
  const draft = useQuery({ queryKey: ["draft", pid], queryFn: () => api.get<Draft>(`/projects/${pid}/pipelines/default/draft`) });
  const types = useQuery({ queryKey: ["node-types"], queryFn: () => api.get<NodeTypeInfo[]>("/node-types"), staleTime: Infinity });
  if (draft.isLoading || types.isLoading) return <Spinner />;
  if (draft.isError || types.isError || !draft.data || !types.data) return <Notice tone="err">{errorMessage(draft.error ?? types.error)}</Notice>;
  return <BuilderEditor key={`${pid}:${draft.data.etag}`} pid={pid} draft={draft.data} types={types.data} onSaved={() => qc.invalidateQueries({ queryKey: ["draft", pid] })} />;
}

function BuilderEditor({ pid, draft, types, onSaved }: { pid: string; draft: Draft; types: NodeTypeInfo[]; onSaved: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [spec, setSpec] = useState<Spec>(draft.spec);
  const [search, setSearch] = useSearchParams();
  const [wizard, setWizard] = useState(() => search.get("recommend") === "1");
  const closeWizard = () => { setWizard(false); if (search.has("recommend")) { const next = new URLSearchParams(search); next.delete("recommend"); setSearch(next, { replace: true }); } };
  const [selected, setSelected] = useState<string | null>(spec.nodes.find((n) => n.type.startsWith("fuse"))?.id ?? spec.nodes[0]?.id ?? null);
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<DryRun | null>(null);
  const [indexJob, setIndexJob] = useState<string | null>(null);
  const dirty = JSON.stringify(spec) !== JSON.stringify(draft.spec);

  const validation = useQuery({
    queryKey: ["validate", pid, JSON.stringify(spec)],
    queryFn: () => api.post<{ issues: Draft["issues"]; config_hash: string; offline_hash: string }>(`/projects/${pid}/pipelines/default:validate`, spec),
  });
  const issues = validation.data?.issues ?? draft.issues;
  const offlineChanged = validation.data ? validation.data.offline_hash !== draft.offline_hash : false;
  const versions = useQuery({ queryKey: ["versions", pid], queryFn: () => api.get<VersionInfo[]>(`/projects/${pid}/pipelines/default/versions`) });

  const job = useQuery({
    queryKey: ["job", indexJob],
    enabled: !!indexJob,
    queryFn: () => api.get<JobInfo>(`/jobs/${indexJob}`),
    refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.status) ? 800 : false),
  });

  const save = useMutation({
    mutationFn: () => api.put<Draft>(`/projects/${pid}/pipelines/default/draft`, spec, draft.etag),
    onSuccess: () => {
      toast({ tone: "ok", message: "초안을 저장했어요 — 활성 버전은 그대로예요. 버전으로 저장해야 평가·내보내기에 쓸 수 있어요." });
      onSaved();
    },
    onError: (e) =>
      toast({ tone: "err", message: e instanceof ApiError && e.body.code === "DRAFT_CONFLICT" ? "다른 창에서 초안이 바뀌었어요 — 새로고침해 차이를 확인하세요." : errorMessage(e) }),
  });
  const run = useMutation({
    mutationFn: () => api.post<DryRun>(`/projects/${pid}/pipelines/default:dry-run`, { question, spec }),
    onSuccess: setResult,
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const buildIndex = useMutation({
    mutationFn: () => api.post<{ index_id: string; job_id: string | null; reused: boolean }>(`/projects/${pid}/indexes`, { spec }),
    onSuccess: (r) => {
      if (r.reused) toast({ tone: "neutral", message: "같은 설정의 색인이 이미 있어요 — 그대로 써요." });
      else {
        setIndexJob(r.job_id);
        toast({ tone: "neutral", message: "색인을 만드는 중이에요 — 그동안 다른 설정을 바꿔도 돼요." });
      }
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const freeze = useMutation({
    mutationFn: () => api.post<VersionInfo>(`/projects/${pid}/pipelines/default/versions`, { note: null }),
    onSuccess: (v) => {
      qc.invalidateQueries({ queryKey: ["versions", pid] });
      toast({ tone: "ok", message: `v${v.seq}로 저장했어요 — 활성화하면 이 구성으로 평가해요.` });
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const activate = useMutation({
    mutationFn: (vid: string) => api.post(`/projects/${pid}/pipelines/default/versions/${vid}:activate`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["versions", pid] });
      onSaved();
    },
  });

  const pos = useMemo(() => layout(spec), [spec]);
  const nodes: Node[] = spec.nodes.map((n) => {
    const t = types.find((x) => x.type === n.type);
    const bad = issues.some((i) => i.node === n.id);
    return {
      id: n.id,
      position: pos[n.id],
      data: { label: `${t?.label ?? n.type}${bad ? " · 오류" : ""}` },
      className: `flow-node ${spec.lanes.offline.includes(n.id) ? "flow-node--offline" : "flow-node--online"} ${n.id === selected ? "is-selected" : ""} ${bad ? "is-error" : ""}`,
      draggable: false,
      connectable: false,
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
    };
  });
  const edges: Edge[] = spec.edges.map(([a, b]) => ({ id: `${a}-${b}`, source: a, target: b }));
  const sel = spec.nodes.find((n) => n.id === selected) ?? null;
  const indexing = job.data && ["queued", "running"].includes(job.data.status);

  const updateNode = (id: string, patch: Partial<{ type: string; params: Record<string, unknown> }>) =>
    setSpec((s) => ({ ...s, nodes: s.nodes.map((n) => (n.id === id ? { ...n, ...patch } : n)) }));
  const swap = (id: string, type: string) => {
    const t = types.find((x) => x.type === type);
    const defaults = Object.fromEntries(Object.entries(t?.params_schema.properties ?? {}).filter(([, p]) => p.default !== undefined).map(([k, p]) => [k, p.default]));
    updateNode(id, { type, params: defaults });
  };
  const active = versions.data?.find((v) => v.active);

  return (
    <div className="page page--wide">
      <header className="page__head">
        <div>
          <h1 className="page__title">Builder</h1>
          <p className="page__sub">
            가이드 모드 · 노드 {spec.nodes.length}개 · {issues.length ? `오류 ${issues.length}건` : "검증 통과"} · 활성 버전 {active ? `v${active.seq}` : "없음"}
            {dirty && " · 저장하지 않은 변경 있음"}
          </p>
        </div>
        <div className="row">
          <Button onClick={() => setWizard(true)}>추천 구성</Button>
          <Link to={`/projects/${pid}/builder/versions`}>버전 비교</Link>
          <Button onClick={() => setSpec(draft.spec)} disabled={!dirty}>
            되돌리기
          </Button>
          <Button variant="primary" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
            초안 저장
          </Button>
          <Button onClick={() => freeze.mutate()} disabled={dirty || issues.length > 0 || freeze.isPending} title={dirty ? "초안을 먼저 저장하세요" : undefined}>
            버전으로 저장
          </Button>
        </div>
      </header>

      {wizard && <RecommendationWizard pid={pid} open={wizard} dirty={dirty} onClose={closeWizard} onApply={(next) => { setSpec(next); setSelected(next.nodes.find((n) => n.type === "fuse.rrf")?.id ?? next.nodes[0]?.id ?? null); setResult(null); closeWizard(); }} />}
      {offlineChanged && <Notice tone="warn">구축 레인 설정을 바꿨어요 — 이 설정으로 실행하려면 색인을 새로 만들어야 해요. 질문 레인 설정은 재색인 없이 바로 반영돼요.</Notice>}

      <div className="builder">
        <section className="builder__canvas card" aria-label="파이프라인 캔버스">
          <div className="lane-label lane-label--offline">구축 레인 (색인)</div>
          <div className="lane-label lane-label--online">질문 레인 (검색)</div>
          <ReactFlow nodes={nodes} edges={edges} onNodeClick={(_, n) => setSelected(n.id)} fitView fitViewOptions={{ padding: 0.1, minZoom: 0.55, maxZoom: 1.1 }} nodesDraggable={false} nodesConnectable={false} proOptions={{ hideAttribution: true }}>
            <Background />
            <Controls showInteractive={false} />
          </ReactFlow>
        </section>
        <aside className="builder__inspector" aria-label="노드 인스펙터">
          <SelectField
            id="node-pick"
            label="노드 선택"
            value={selected ?? ""}
            onChange={(e) => setSelected(e.target.value)}
            options={spec.nodes.map((n) => ({ value: n.id, label: `${types.find((t) => t.type === n.type)?.label ?? n.type} (${n.id})` }))}
            hint="캔버스에서 눌러도 되고, 키보드로는 여기서 고르세요."
          />
          {sel ? (
            <Inspector key={sel.id + sel.type} node={sel} types={types} issues={issues} comparisonEtag={dirty || issues.length ? undefined : draft.etag} onChange={(params) => updateNode(sel.id, { params })} onSwap={(t) => swap(sel.id, t)} />
          ) : (
            <Card>
              <EmptyState title="노드를 고르세요" body="캔버스에서 노드를 누르면 설정이 여기 나와요." />
            </Card>
          )}
          {issues.filter((i) => !i.node).map((i) => (
            <Notice key={i.code} tone="err">
              {i.message}
            </Notice>
          ))}
        </aside>
      </div>

      <Card title="맥락·추론 구성 (실험적)">
        <p className="muted">가이드 구성에 필요한 노드만 추가하세요. 적응형·Multi-hop 검색은 BM25 노드의 ‘노드 바꾸기’에서 선택해요. 실제 데이터의 성능 향상은 아직 검증되지 않았어요.</p>
        <div className="row wrap">
          {([["query.context", "대화 맥락"], ["query.decompose", "질문 분해"], ["filter.temporal", "시간 필터"]] as [ReasoningKind, string][]).map(([kind, label]) => {
            const existing = spec.nodes.find((n) => n.type === kind);
            const next = toggleReasoning(spec, kind, types);
            return <Button key={kind} size="sm" disabled={!next} onClick={() => {
              if (!next) return;
              setSpec(next);
              setSelected(existing ? next.nodes.find((n) => n.type === "query.input")?.id ?? null : next.nodes.find((n) => n.type === kind)?.id ?? null);
            }}>{label} {existing ? "제거" : "추가"}</Button>;
          })}
        </div>
        <p className="field__hint">연결이 모호한 구성에서는 추가·제거를 제한해요. 시간 필터의 유효기간은 노드 설정에서 입력하세요.</p>
      </Card>

      <Card title="시험 실행 (dry-run)" actions={<span className="muted mono">config {(validation.data?.config_hash ?? draft.config_hash).slice(0, 8)}</span>}>
        <form
          className="row console"
          onSubmit={(e) => {
            e.preventDefault();
            if (question.trim()) run.mutate();
          }}
        >
          <input className="input console__q" aria-label="시험 질문" placeholder="예: 연차 휴가는 1년에 며칠인가요?" value={question} onChange={(e) => setQuestion(e.target.value)} />
          <Button type="submit" variant="primary" disabled={!question.trim() || run.isPending || issues.length > 0}>
            {run.isPending ? "실행 중…" : "시험 실행"}
          </Button>
          <Button onClick={() => buildIndex.mutate()} disabled={buildIndex.isPending || !!indexing || issues.length > 0}>
            {indexing ? `색인 중 ${job.data?.progress_done}/${job.data?.progress_total || "—"}` : "색인 만들기"}
          </Button>
        </form>
        {job.data?.status === "failed" && <Notice tone="err">색인을 만들지 못했어요 — {job.data.error?.message}</Notice>}
        {job.data?.status === "succeeded" && <Notice tone="ok">색인을 만들었어요 — 시험 실행을 누르면 이 색인으로 실행해요.</Notice>}
        {result?.status === "needs_index" && <Notice tone="warn">{result.message}</Notice>}
        {result?.status === "invalid" && <Notice tone="err">검증 오류가 있어 실행하지 않았어요.</Notice>}
        {result?.status === "ok" && <DryRunView r={result} />}
      </Card>

      {(versions.data?.length ?? 0) > 0 && (
        <Card title="버전">
          <table className="table">
            <thead>
              <tr>
                <th>버전</th>
                <th>config</th>
                <th>저장</th>
                <th className="table__actions">상태</th>
              </tr>
            </thead>
            <tbody>
              {versions.data!.map((v) => (
                <tr key={v.id}>
                  <td>v{v.seq}</td>
                  <td className="mono">{v.config_hash.slice(0, 8)}</td>
                  <td className="muted">{new Date(v.created_at).toLocaleString("ko-KR")}</td>
                  <td className="table__actions">
                    {v.active ? <Badge tone="ok">활성</Badge> : <Button size="sm" onClick={() => activate.mutate(v.id)}>활성화</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}

function DryRunView({ r }: { r: DryRun }) {
  return (
    <div className="dryrun">
      {r.queries && r.queries.length > 1 && <p className="muted">확장 질의: {r.queries.join(" / ")}</p>}
      <ol className="stage-list" aria-label="단계별 결과">
        {r.stages?.map((st) => (
          <li key={st.name} className="stage">
            <div className="row">
              <strong>{st.name}</strong>
              <span className="muted">
                후보 {st.candidates.length}개 · {st.latency_ms.toFixed(1)} ms
              </span>
            </div>
          </li>
        ))}
      </ol>
      <h3 className="section-title">최종 후보 {r.candidates?.length ?? 0}개</h3>
      <ol className="result-list" aria-label="최종 후보">
        {r.stages?.at(-1)?.candidates.map((c) => (
          <li key={c.chunk_id}>
            <Badge>#{c.rank}</Badge> <span className="muted mono">{c.score_type} {c.score.toFixed(4)}</span> · <span className="muted">{String(c.meta.document ?? "")}</span>
            <p className="result-text">{c.text}</p>
          </li>
        ))}
      </ol>
      {(r.filter_dropped?.length ?? 0) > 0 && <p className="muted">필터로 제외: {r.filter_dropped!.length}개</p>}
    </div>
  );
}
