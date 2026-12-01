import { useEffect, useState } from "react";
import { ApiError, apiGet, type Health } from "./api/client";

type State = { kind: "loading" } | { kind: "ok"; health: Health } | { kind: "error"; message: string };

// STEP 01 셸: 앱 틀과 백엔드 연결 상태만 보여 준다. 화면(G01 등)은 STEP 02부터.
export function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let alive = true;
    apiGet<Health>("/health")
      .then((health) => alive && setState({ kind: "ok", health }))
      .catch((e: unknown) => {
        const message = e instanceof ApiError ? e.body.message : "백엔드에 연결하지 못했어요. rag-studio가 실행 중인지 확인하세요.";
        if (alive) setState({ kind: "error", message });
      });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <div className="shell">
      <aside className="shell__sidebar" aria-label="전역 메뉴">
        <div className="shell__brand">RAG Studio</div>
      </aside>
      <main className="shell__main">
        <h1 className="shell__title">모든 프로젝트</h1>
        <p className="shell__status" role="status">
          {state.kind === "loading" && "백엔드 확인 중…"}
          {state.kind === "ok" && `연결됨 · ${state.health.mode === "local" ? "로컬" : "Vercel"} 모드 · DB ${state.health.db}`}
          {state.kind === "error" && state.message}
        </p>
      </main>
    </div>
  );
}
