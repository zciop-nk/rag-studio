// Builder 계약 타입(backend runtime/nodes.py · application/pipelines.py와 같은 모양)

export interface JsonSchemaProp {
  type?: string;
  title?: string;
  description?: string;
  default?: unknown;
  minimum?: number;
  maximum?: number;
  enum?: string[];
  const?: string;
  additionalProperties?: unknown;
}

export interface NodeTypeInfo {
  type: string;
  lane: "offline" | "online";
  label: string;
  description: string;
  inputs: string[];
  output: string;
  glossary: string | null;
  params_schema: { properties?: Record<string, JsonSchemaProp>; required?: string[] };
}

export interface SpecNode {
  id: string;
  type: string;
  params: Record<string, unknown>;
}

export interface Spec {
  schema_version: 1;
  nodes: SpecNode[];
  edges: [string, string][];
  lanes: { offline: string[]; online: string[] };
}

export interface Issue {
  node: string | null;
  code: string;
  message: string;
  param?: string;
}

export interface Draft {
  pipeline_id: string;
  name: string;
  etag: number;
  spec: Spec;
  config_hash: string;
  offline_hash: string;
  issues: Issue[];
  active_version_id: string | null;
}

export interface DryRunCandidate {
  chunk_id: string;
  rank: number;
  score: number;
  score_type: string;
  text: string;
  meta: Record<string, unknown>;
}

export interface DryRun {
  status: "ok" | "needs_index" | "invalid";
  config_hash: string;
  offline_hash: string;
  issues: Issue[];
  order: string[];
  message?: string;
  snapshot_id?: string;
  index_id?: string;
  stages?: { name: string; latency_ms: number; candidates: DryRunCandidate[] }[];
  candidates?: string[];
  queries?: string[];
  filter_dropped?: { id: string; reason: string; stage: string }[];
}

export interface VersionInfo {
  id: string;
  seq: number;
  config_hash: string;
  offline_hash: string;
  note: string | null;
  created_at: string;
  active?: boolean;
}

/** 열거형 스키마: Pydantic Literal은 enum 또는 const로 나온다 */
export function enumOf(p: JsonSchemaProp): string[] | null {
  if (p.enum) return p.enum;
  if (p.const) return [p.const];
  return null;
}

/** 위상 깊이로 노드 위치를 정한다(구축 레인은 위, 질문 레인은 아래). */
export function layout(spec: Spec): Record<string, { x: number; y: number }> {
  const depth: Record<string, number> = {};
  const incoming = (id: string) => spec.edges.filter(([, b]) => b === id).map(([a]) => a);
  const visit = (id: string): number => {
    if (depth[id] !== undefined) return depth[id];
    const ins = incoming(id);
    depth[id] = ins.length ? Math.max(...ins.map(visit)) + 1 : 0;
    return depth[id];
  };
  spec.nodes.forEach((n) => visit(n.id));
  const pos: Record<string, { x: number; y: number }> = {};
  const used: Record<string, number> = {};
  for (const n of spec.nodes) {
    const lane = spec.lanes.offline.includes(n.id) ? 0 : 1;
    const key = `${lane}:${depth[n.id]}`;
    const row = used[key] ?? 0;
    used[key] = row + 1;
    pos[n.id] = { x: 40 + depth[n.id] * 190, y: (lane === 0 ? 40 : 260) + row * 80 };
  }
  return pos;
}
