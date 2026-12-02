import { describe, expect, it } from "vitest";
import { addNode, connectionError, deleteNode, duplicateNode, historyChange, historyRedo, historyUndo } from "./freeGraph";
import type { NodeTypeInfo, Spec } from "./types";

const types: NodeTypeInfo[] = ["query.input", "query.expand", "query.decompose"].map((type) => ({
  type, lane: "online", label: type, description: "", output: "query",
  inputs: type === "query.input" ? [] : ["query"], glossary: null, params_schema: {},
}));
const spec: Spec = { schema_version: 1, nodes: [{ id: "q", type: "query.input", params: {} },
  { id: "a", type: "query.expand", params: {} }, { id: "b", type: "query.decompose", params: {} }],
  edges: [["q", "a"], ["a", "b"]], lanes: { offline: [], online: ["q", "a", "b"] } };

describe("자유 DAG", () => {
  it("순환과 중복과 잘못된 포트를 차단한다", () => {
    expect(connectionError(spec, types, "b", "a")).toContain("순환");
    expect(connectionError(spec, types, "q", "a")).toContain("이미");
    expect(connectionError(spec, types, "a", "q")).toContain("포트");
    expect(connectionError(spec, types, "q", "b")).toContain("하나만");
  });
  it("편집 기록은 원본 스펙을 변경하지 않고 왕복한다", () => {
    const add = addNode(spec, types[1]);
    expect(connectionError(add.spec, types, "b", add.id)).toBeNull();
    const connected: Spec = { ...add.spec, edges: [...add.spec.edges, ["b", add.id]] };
    const removed = deleteNode(connected, add.id);
    expect(removed).toEqual(spec);
    const h = historyChange({ current: spec, past: [], future: [] }, connected);
    const undone = historyUndo(h);
    expect(undone.current).toEqual(spec);
    expect(historyRedo(undone).current).toEqual(connected);
    const dup = duplicateNode(spec, "a")!;
    expect(dup.spec.edges).toEqual(spec.edges);
    expect(dup.id).not.toBe("a");
  });
});
