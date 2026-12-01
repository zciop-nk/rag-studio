import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })),
  );
}

describe("App 셸", () => {
  it("백엔드 연결 상태를 보여 준다", async () => {
    stubFetch(200, { data: { ok: true, mode: "local", db: "sqlite" } });
    render(<App />);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("연결됨 · 로컬 모드 · DB sqlite"));
  });

  it("오류 응답의 message를 그대로 보여 준다", async () => {
    stubFetch(503, { error: { code: "DB_DOWN", message: "DB에 연결할 수 없어요", retryable: true, request_id: "r1" } });
    render(<App />);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("DB에 연결할 수 없어요"));
  });

  it("연결 실패 시 다음 행동을 안내한다", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("rag-studio가 실행 중인지"));
  });
});
