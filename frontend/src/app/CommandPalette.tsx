// G04: 이동만 즉시 실행. 실행 명령은 작업 화면을 열고 기존 확인/실행 버튼을 그대로 사용한다.
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, errorMessage, type Project } from "../api/client";
import { Button, Notice, Spinner } from "../components/ui";
import { Modal } from "../components/Modal";

type Command = { group: string; label: string; detail: string; to: string };
export function CommandPalette({ pid }: { pid?: string }) {
  const nav = useNavigate();
  const [open, setOpen] = useState(false), [q, setQ] = useState(""), [active, setActive] = useState(0);
  const projects = useQuery({ queryKey: ["projects", "palette"], queryFn: () => api.get<Project[]>("/projects"), enabled: open });
  const show = () => { setQ(""); setActive(0); setOpen(true); };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        if (!open && document.querySelector('[role="dialog"]')) return;
        e.preventDefault();
        setOpen((v) => !v); setQ(""); setActive(0);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open]);
  const base = pid ? `/projects/${pid}` : "";
  const global: Command[] = [
    { group: "이동", label: "모든 프로젝트", detail: "프로젝트 목록", to: "/" },
    { group: "이동", label: "템플릿 라이브러리", detail: "구성 재사용", to: pid ? `/templates?project=${encodeURIComponent(pid)}` : "/templates" },
    { group: "이동", label: "앱 설정", detail: "일반 설정", to: "/settings/general" },
    ...(pid ? [["홈", ""], ["자료", "/sources"], ["Builder", "/builder"], ["Playground", "/playground"], ["평가셋", "/datasets"], ["평가", "/evaluations"], ["실험", "/experiments"], ["자동 최적화", "/optimize"], ["외부 RAG", "/connections"], ["실행 이력", "/jobs"], ["내보내기", "/export"], ["프로젝트 설정", "/settings"]].map(([label, path]) => ({ group: "이동", label, detail: "현재 프로젝트", to: base + path })) : []),
    ...(projects.data ?? []).map((p) => ({ group: "프로젝트 전환", label: p.name, detail: p.id, to: `/projects/${p.id}` })),
    ...(pid ? [["색인 만들기", "/builder"], ["시험 실행", "/builder"], ["질문 실행", "/playground"], ["평가 실행", "/evaluations"], ["최적화 실행", "/optimize"], ["내보내기 검토", "/export"]].map(([label, path]) => ({ group: "실행", label, detail: "설정·확인 화면 열기 (자동 실행 안 함)", to: base + path })) : []),
  ];
  const term = q.trim().toLowerCase();
  const commands = global.filter((c) => (c.group + " " + c.label + " " + c.detail).toLowerCase().includes(term));
  const index = Math.min(active, Math.max(0, commands.length - 1));
  const execute = (c: Command) => { setOpen(false); nav(c.to); };
  return <><Button variant="ghost" onClick={show} aria-keyshortcuts="Control+K Meta+K">명령 검색 · {navigator.platform.toLowerCase().includes("mac") ? "⌘K" : "Ctrl+K"}</Button>
    <Modal open={open} onOpenChange={setOpen} title="명령 팔레트" description="화면 이동·프로젝트 전환·실행 준비를 검색하세요. 방향키와 Enter를 사용할 수 있어요.">
      <input autoFocus className="input command-search" aria-label="명령 검색" placeholder="예: 평가, 프로젝트 이름" value={q} onChange={(e) => { setQ(e.target.value); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(0, Math.min(commands.length - 1, index + (e.key === "ArrowDown" ? 1 : -1)))); }
          if (e.key === "Enter" && commands[index]) { e.preventDefault(); execute(commands[index]); }
        }} />
      {projects.isLoading && <Spinner />}{projects.isError && <Notice tone="warn">{errorMessage(projects.error)}</Notice>}
      {commands.length === 0 && <p className="muted">검색 결과가 없어요.</p>}
      <div className="command-results">{["이동", "프로젝트 전환", "실행"].map((group) => {
        const entries = commands.filter((c) => c.group === group);
        return entries.length > 0 && <section key={group} aria-label={group}><h3 className="section-title">{group}</h3>{entries.map((c) => <button key={c.group + c.label + c.to} type="button" className={`command-item ${commands[index] === c ? "is-active" : ""}`} onClick={() => execute(c)}><strong>{c.label}</strong><span className="muted">{c.detail}</span></button>)}</section>;
      })}</div>
      <p className="muted">↑ ↓ 선택 · Enter 열기 · Esc 닫기</p>
    </Modal></>;
}
