// P06 Builder · 버전 비교: ① 설정 차이 ② 같은 조건 평가 결과 ③ JSON 차이 ④ 되돌리기(새 버전으로 — 이력 보존)
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type PipelineVersionInfo, type SpecChange, type VersionDiff } from "../api/client";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Notice, SelectField, Spinner } from "../components/ui";
import { METRIC_LABEL } from "./EvaluationsPage";
import { denominators, metricValue } from "./EvalReportPage";

const KIND: Record<SpecChange["kind"], string> = {
  node_added: "노드 추가",
  node_removed: "노드 삭제",
  type_changed: "노드 종류 변경",
  param_changed: "설정 변경",
  edge_added: "연결 추가",
  edge_removed: "연결 삭제",
  lane_changed: "레인 변경",
};

function show(v: unknown): string {
  if (v === null || v === undefined) return "—";
  return typeof v === "string" ? v : JSON.stringify(v);
}

export function VersionComparePage() {
  const { pid = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const versions = useQuery({ queryKey: ["versions", pid], queryFn: () => api.get<PipelineVersionInfo[]>(`/projects/${pid}/pipelines/default/versions`) });
  const list = versions.data ?? [];
  const active = list.find((v) => v.active);
  const a = params.get("a") ?? list.find((v) => !v.active)?.id ?? list[1]?.id ?? "";
  const b = params.get("b") ?? active?.id ?? list[0]?.id ?? "";
  const diff = useQuery({
    queryKey: ["version-diff", pid, a, b],
    enabled: !!a && !!b && a !== b,
    queryFn: () => api.get<VersionDiff>(`/projects/${pid}/pipelines/default/versions/${a}/diff/${b}`),
  });
  const restore = useMutation({
    mutationFn: () => api.post<{ version: { id: string; seq: number } }>(`/projects/${pid}/pipelines/default/versions/${a}:restore`),
    onSuccess: (r) => {
      setConfirm(false);
      qc.invalidateQueries({ queryKey: ["versions", pid] });
      qc.invalidateQueries({ queryKey: ["pipeline", pid] });
      setParams({ a, b: r.version.id });
      toast({ tone: "ok", message: `v${r.version.seq}을 새 활성 버전으로 만들었어요 — 이전 버전 이력은 그대로예요` });
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const opts = list.map((v) => ({ value: v.id, label: `v${v.seq}${v.active ? " (활성)" : ""}${v.note ? ` · ${v.note}` : ""}` }));
  const d = diff.data;

  return (
    <div className="page page--wide">
      <p className="muted">
        <Link to={`/projects/${pid}/builder`}>Builder</Link> / 버전 비교
      </p>
      <header className="page__head">
        <div>
          <h1 className="page__title">버전 비교</h1>
          <p className="page__sub">두 버전의 설정 차이와, 같은 조건(평가셋·split·스냅샷·k·지표 정의)에서 측정한 결과를 함께 봐요.</p>
        </div>
        {d && (
          <Button variant="primary" onClick={() => setConfirm(true)} disabled={restore.isPending}>
            v{d.a.seq}로 되돌리기
          </Button>
        )}
      </header>

      {versions.isLoading ? (
        <Spinner />
      ) : list.length < 2 ? (
        <Card>
          <EmptyState title="비교할 버전이 2개 이상 필요해요" body="Builder에서 구성을 바꾸고 버전으로 저장하세요." actions={<Link to={`/projects/${pid}/builder`}>Builder로</Link>} />
        </Card>
      ) : (
        <>
          <div className="row wrap">
            <SelectField id="ver-a" label="이전(A)" value={a} onChange={(e) => setParams({ a: e.target.value, b })} options={opts} />
            <SelectField id="ver-b" label="비교(B)" value={b} onChange={(e) => setParams({ a, b: e.target.value })} options={opts} />
          </div>
          {a === b && <Notice tone="warn">서로 다른 두 버전을 고르세요.</Notice>}
          {diff.isError && <Notice tone="err">{errorMessage(diff.error)}</Notice>}
          {d && (
            <div className="stack">
              <Card title={`설정 차이 · v${d.a.seq} → v${d.b.seq}`}>
                {d.changes.length === 0 ? (
                  <p className="muted">설정이 같아요{d.same_config ? " (구성 해시 동일)" : ""}.</p>
                ) : (
                  <table className="table">
                    <thead>
                      <tr>
                        <th>변경</th>
                        <th>대상</th>
                        <th>v{d.a.seq}</th>
                        <th>v{d.b.seq}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.changes.map((c, i) => (
                        <tr key={i}>
                          <td>
                            <Badge tone={c.kind.endsWith("removed") ? "err" : c.kind.endsWith("added") ? "ok" : "warn"}>{KIND[c.kind]}</Badge>
                          </td>
                          <td className="mono">
                            {c.node}
                            {c.path ? ` · ${c.path}` : ""}
                          </td>
                          <td className="mono">{show(c.a)}</td>
                          <td className="mono">{show(c.b)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>

              {d.impact && <Card title="변경 영향 및 다음 검증"><p>{d.impact.recommendation}</p><p className="muted">색인 설정 변경: {d.impact.requires_index ? "있음" : "없음"} · 영향 노드 {d.impact.affected_nodes.length ? d.impact.affected_nodes.join(", ") : "없음"}</p><p className="muted">구성 기반 권고이며 실제 성능 개선은 평가 후 판단해요.</p></Card>}
              <Card title="같은 조건 평가 결과">
                {d.results.length === 0 ? (
                  <EmptyState
                    title="같은 조건 평가가 없어요"
                    body="두 버전을 같은 평가셋·스냅샷·k로 평가해야 결과를 비교할 수 있어요. 실험에서 두 버전을 후보로 넣으면 조건이 고정돼요."
                    actions={
                      <Link className="btn btn--primary btn--sm" to={`/projects/${pid}/experiments`}>
                        둘 다 평가하기(실험)
                      </Link>
                    }
                  />
                ) : (
                  d.results.map((r) => (
                    <div key={`${r.condition.dataset_id}:${r.condition.k}:${r.condition.split}`}>
                      <p className="muted">
                        조건: 평가셋 {r.condition.dataset_id} · split {r.condition.split ?? "전체"} · 스냅샷 {r.condition.snapshot_id} · k={r.condition.k} · 지표 정의 v{r.condition.metric_def_version}
                      </p>
                      <table className="table">
                        <thead>
                          <tr>
                            <th>지표</th>
                            <th>
                              <Link to={`/projects/${pid}/evaluations/${r.a.evaluation_id}`}>v{d.a.seq}</Link>
                            </th>
                            <th>
                              <Link to={`/projects/${pid}/evaluations/${r.b.evaluation_id}`}>v{d.b.seq}</Link>
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {Object.keys(r.a.metrics).map((m) => (
                            <tr key={m}>
                              <td>
                                {METRIC_LABEL[m] ?? m}
                                {r.a.metrics[m].k ? `@${r.a.metrics[m].k}` : ""}
                              </td>
                              <td>
                                {metricValue(r.a.metrics[m])} <span className="muted">{denominators(r.a.metrics[m])}</span>
                              </td>
                              <td>
                                {metricValue(r.b.metrics[m])} <span className="muted">{r.b.metrics[m] ? denominators(r.b.metrics[m]) : ""}</span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))
                )}
                {d.experiments.length > 0 && (
                  <p>
                    두 버전을 비교한 실험(95% 구간 포함):{" "}
                    {d.experiments.map((x) => (
                      <Link key={x.id} to={`/projects/${pid}/experiments/${x.id}`}>
                        {x.name}{" "}
                      </Link>
                    ))}
                  </p>
                )}
              </Card>

              <Card title="JSON 차이">
                <pre className="json" aria-label="바뀐 항목 JSON">
                  {JSON.stringify(
                    d.changes.map((c) => ({ [c.kind]: c.node + (c.path ? `.${c.path}` : ""), from: c.a, to: c.b })),
                    null,
                    2,
                  )}
                </pre>
              </Card>
            </div>
          )}
        </>
      )}

      <Modal
        open={confirm}
        onOpenChange={setConfirm}
        title={d ? `v${d.a.seq}로 되돌릴까요?` : ""}
        description="고른 이전 버전(A)의 사본을 새 버전으로 만들어 활성화해요. 지금까지의 버전과 평가 기록은 지우지 않아요."
        footer={
          <>
            <Button onClick={() => setConfirm(false)}>취소</Button>
            <Button variant="primary" disabled={restore.isPending} onClick={() => restore.mutate()}>
              새 버전으로 되돌리기
            </Button>
          </>
        }
      >
        {d && (
          <p>
            v{d.a.seq} 설정({d.changes.length}곳이 v{d.b.seq}와 다름)이 새 활성 버전이 돼요. Builder 초안은 바뀌지 않아요.
          </p>
        )}
      </Modal>
    </div>
  );
}
