import { describe, expect, it } from "vitest";
import { toggleReasoning, type NodeTypeInfo, type Spec } from "./types";

const types: NodeTypeInfo[] = [
  ["query.input", "query"], ["query.context", "query"], ["query.decompose", "query"],
  ["retrieve.bm25", "candidates"], ["filter.temporal", "candidates"], ["answer.extractive", "answer"],
].map(([type, output]) => ({ type, output, lane: "online", label: type, description: "", inputs: [], glossary: null, params_schema: {} }));

const spec: Spec = {
  schema_version: 1,
  nodes: [
    { id: "q", type: "query.input", params: {} },
    { id: "r", type: "retrieve.bm25", params: {} },
    { id: "ans", type: "answer.extractive", params: {} },
  ],
  edges: [["q", "r"], ["q", "ans"], ["r", "ans"]],
  lanes: { offline: [], online: ["q", "r", "ans"] },
};

describe("STEP10 가이드 연결", () => {
  it("맥락·분해·시간 필터를 연결하고 제거하면 기존 명세를 복구한다", () => {
    const a = toggleReasoning(spec, "query.context", types)!;
    const b = toggleReasoning(a, "query.decompose", types)!;
    const c = toggleReasoning(b, "filter.temporal", types)!;
    expect(c.edges).toContainEqual(["q", "step10_query_context"]);
    expect(c.edges).toContainEqual(["step10_query_context", "step10_query_decompose"]);
    expect(c.edges).toContainEqual(["step10_query_decompose", "step10_filter_temporal"]);
    expect(c.edges).toContainEqual(["r", "step10_filter_temporal"]);
    expect(c.edges).toContainEqual(["step10_filter_temporal", "ans"]);
    const d = toggleReasoning(c, "filter.temporal", types)!;
    const e = toggleReasoning(d, "query.decompose", types)!;
    const f = toggleReasoning(e, "query.context", types)!;
    expect(f.nodes).toEqual(spec.nodes);
    expect(f.lanes).toEqual(spec.lanes);
    expect([...f.edges].sort()).toEqual([...spec.edges].sort());
  });
  it("최종 후보가 여러 갈래인 구성은 시간 필터를 임의로 연결하지 않는다", () => {
    const extra: Spec = { ...spec, nodes: [...spec.nodes, { id: "r2", type: "retrieve.bm25", params: {} }], edges: [...spec.edges, ["q", "r2"]], lanes: { offline: [], online: [...spec.lanes.online, "r2"] } };
    expect(toggleReasoning(extra, "filter.temporal", types)).toBeNull();
  });
});
