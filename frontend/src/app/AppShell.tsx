import type { ReactNode } from "react";
import { NavLink, Outlet, useParams } from "react-router-dom";
import { useIsFetching, useQuery } from "@tanstack/react-query";
import { api, type Project } from "../api/client";
import { OwnerGate } from "./OwnerGate";
import { CommandPalette } from "./CommandPalette";
import { ThemeSync } from "./ThemeSync";

interface NavItem {
  to: string;
  label: string;
  /** 아직 구현되지 않은 화면: 비활성 + 제공 STEP 표시(가짜 화면을 만들지 않는다) */
  step?: string;
}

const PROJECT_NAV: { group: string; items: { path: string; label: string; step?: string }[] }[] = [
  {
    group: "작업",
    items: [
      { path: "", label: "홈" },
      { path: "sources", label: "자료" },
      { path: "builder", label: "Builder" },
      { path: "playground", label: "Playground" },
    ],
  },
  {
    group: "품질",
    items: [
      { path: "datasets", label: "평가셋" },
      { path: "evaluations", label: "평가" },
      { path: "experiments", label: "실험" },
      { path: "optimize", label: "자동 최적화" },
      { path: "connections", label: "외부 RAG" },
    ],
  },
  {
    group: "운영",
    items: [
      { path: "jobs", label: "실행 이력" },
      { path: "export", label: "내보내기" },
      { path: "settings", label: "프로젝트 설정" },
    ],
  },
];

function Item({ to, label, step, end }: NavItem & { end?: boolean }) {
  if (step) {
    return (
      <span className="nav__item nav__item--disabled" aria-disabled="true" title={`${step}에서 제공해요`}>
        {label}
        <span className="nav__step">{step}</span>
      </span>
    );
  }
  return (
    <NavLink to={to} end={end} className={({ isActive }) => `nav__item ${isActive ? "is-active" : ""}`}>
      {label}
    </NavLink>
  );
}

export function AppShell({ children }: { children?: ReactNode }) {
  return <OwnerGate><DesktopShell>{children}</DesktopShell></OwnerGate>;
}

function DesktopShell({ children }: { children?: ReactNode }) {
  const { pid } = useParams();
  const initialFetches = useIsFetching({ predicate: (query) => query.state.status === "pending" });
  const project = useQuery({
    queryKey: ["project", pid],
    queryFn: () => api.get<Project>(`/projects/${pid}`),
    enabled: !!pid,
  });

  return (
    <div className="shell">
      <ThemeSync />
      <a className="skip-link" href="#main">본문 바로가기</a>
      <aside className="shell__sidebar" aria-label="메뉴">
        <NavLink to="/" className="shell__brand">
          RAG Studio
        </NavLink>
        <nav className="nav" aria-label="전역 메뉴">
          <Item to="/" label="모든 프로젝트" end />
          <Item to={pid ? `/templates?project=${encodeURIComponent(pid)}` : "/templates"} label="템플릿" />
          <Item to="/settings" label="앱 설정" />
          <CommandPalette pid={pid} />
        </nav>
        {pid && (
          <nav className="nav nav--project" aria-label="프로젝트 메뉴">
            <p className="nav__project" title={project.data?.name}>
              {project.data?.name ?? "프로젝트"}
            </p>
            {PROJECT_NAV.map((g) => (
              <div key={g.group} className="nav__group">
                <p className="nav__group-label">{g.group}</p>
                {g.items.map((it) => (
                  <Item key={it.path} to={`/projects/${pid}/${it.path}`} label={it.label} step={it.step} end={it.path === ""} />
                ))}
              </div>
            ))}
          </nav>
        )}
      </aside>
      <main className="shell__main" id="main" tabIndex={-1} aria-busy={initialFetches > 0}>
        {project.data?.is_sample && (
          <div className="sample-bar" role="note">
            샘플 데이터 — 직접 만든 가상 사내 규정이에요. 실제 회사·인물과 관계없어요.
          </div>
        )}
        {children ?? <Outlet />}
      </main>
    </div>
  );
}
