// P20 프로젝트 설정
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type BudgetSettings, type Project, type ProjectLanguage } from "../api/client";
import { Button, Card, Checkbox, Notice, SelectField, Spinner, TextField } from "../components/ui";
import { Modal } from "../components/Modal";
import { ProjectArchiveActions } from "./OperationsSettings";
import { useToast } from "../components/Toast";

export function ProjectSettings() {
  const { pid = "" } = useParams();
  const project = useQuery({ queryKey: ["project", pid], queryFn: () => api.get<Project>(`/projects/${pid}`) });
  if (project.isLoading) return <Spinner />;
  if (project.isError || !project.data) return <Notice tone="err">{errorMessage(project.error)}</Notice>;
  return <ProjectSettingsForm key={project.data.updated_at} pid={pid} initial={project.data} />;
}

function ProjectSettingsForm({ pid, initial }: { pid: string; initial: Project }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const appBudget = useQuery({ queryKey: ["settings", "budget"], queryFn: () => api.get<BudgetSettings>("/settings/budget") });

  const [name, setName] = useState(initial.name);
  const [language, setLanguage] = useState<ProjectLanguage>(initial.language);
  const [budget, setBudget] = useState(String(initial.budget_limit));
  const [modes, setModes] = useState<string[]>(initial.modes);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmId, setConfirmId] = useState("");

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["project", pid] });
    qc.invalidateQueries({ queryKey: ["projects"] });
    qc.invalidateQueries({ queryKey: ["overview", pid] });
  };
  const save = useMutation({
    mutationFn: () => api.patch<Project>(`/projects/${pid}`, { name, language, budget_limit: Number(budget), modes }),
    onSuccess: () => {
      invalidate();
      toast({ tone: "ok", message: "설정을 저장했어요 — 이 프로젝트에만 적용돼요." });
    },
  });
  const archive = useMutation({
    mutationFn: () => api.post<Project>(`/projects/${pid}:archive`),
    onSuccess: (p) => {
      invalidate();
      toast({ tone: "neutral", message: `‘${p.name}’을 보관했어요.` });
      nav("/");
    },
    onError: (e) => toast({ tone: "err", message: errorMessage(e) }),
  });
  const remove = useMutation({
    mutationFn: () => api.del<Project & { restorable_days: number }>(`/projects/${pid}?confirm=${encodeURIComponent(confirmId)}`),
    onSuccess: (p) => {
      invalidate();
      setConfirmOpen(false);
      toast({
        tone: "neutral",
        message: `‘${p.name}’을 휴지통으로 옮겼어요 — ${p.restorable_days}일 안에 되돌릴 수 있어요.`,
        action: { label: "되돌리기", onClick: () => api.post(`/projects/${p.id}:restore`).then(invalidate) },
      });
      nav("/");
    },
  });

  const appLimit = appBudget.data?.app_limit ?? 0;
  const budgetNum = Number(budget);
  const budgetError = Number.isNaN(budgetNum) || budgetNum < 0 ? "0 이상의 숫자를 입력하세요" : budgetNum > appLimit ? `앱 한도(${appLimit.toLocaleString("ko-KR")}원)보다 클 수 없어요` : null;
  const toggleMode = (m: string) => setModes((xs) => (xs.includes(m) ? xs.filter((x) => x !== m) : [...xs, m]));

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1 className="page__title">프로젝트 설정</h1>
          <p className="page__sub">이 프로젝트에만 적용돼요. 다른 프로젝트에는 전파되지 않아요.</p>
        </div>
      </header>

      <Card title="일반">
        <TextField id="p-name" label="이름" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
        <SelectField
          id="p-lang"
          label="자료 언어"
          value={language}
          onChange={(e) => setLanguage(e.target.value as ProjectLanguage)}
          options={[
            { value: "ko", label: "한국어" },
            { value: "en", label: "영어" },
            { value: "mixed", label: "한국어·영어 섞임" },
          ]}
        />
        <fieldset className="field">
          <legend className="field__label">방식</legend>
          <Checkbox id="m-build" label="구축" checked={modes.includes("build")} onChange={() => toggleMode("build")} />
          <Checkbox id="m-eval" label="평가" checked={modes.includes("evaluate")} onChange={() => toggleMode("evaluate")} />
        </fieldset>
      </Card>

      <Card title="모델·비용">
        <TextField
          id="p-budget"
          label="프로젝트 비용 한도(원)"
          inputMode="numeric"
          value={budget}
          onChange={(e) => setBudget(e.target.value)}
          error={budgetError}
          hint={
            <>
              앱 한도 {appLimit.toLocaleString("ko-KR")}원 이하 · <Link to="/settings/budget">앱 비용 설정</Link>
            </>
          }
        />
        <p className="muted">사용할 모델은 Builder에서 선택해요. <Link to="/settings/library">설치 모델·사용처 보기</Link></p>
      </Card>

      {save.isError && <Notice tone="err">{errorMessage(save.error)}</Notice>}
      <div className="row">
        <Button variant="primary" onClick={() => save.mutate()} disabled={!!budgetError || modes.length === 0 || !name.trim() || save.isPending}>
          {save.isPending ? "저장 중…" : "변경 저장"}
        </Button>
      </div>

      <ProjectArchiveActions pid={pid} />

      <Card title="위험 구역" className="danger-zone">
        <p className="muted">보관하면 목록에서 숨겨지고, 삭제하면 휴지통에서 30일 동안 되돌릴 수 있어요.</p>
        <div className="row">
          <Button onClick={() => archive.mutate()}>보관</Button>
          <Button variant="danger" onClick={() => { setConfirmId(""); setConfirmOpen(true); }}>
            삭제…
          </Button>
        </div>
      </Card>

      <Modal
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="프로젝트를 휴지통으로 옮길까요?"
        description={`원문·색인·평가 기록이 함께 옮겨져요. 30일 안에 되돌릴 수 있어요. 확인하려면 프로젝트 ID ${pid}를 입력하세요.`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmOpen(false)}>
              취소
            </Button>
            <Button variant="danger" disabled={confirmId !== pid || remove.isPending} onClick={() => remove.mutate()}>
              휴지통으로 옮기기
            </Button>
          </>
        }
      >
        <TextField id="confirm-id" label="프로젝트 ID" value={confirmId} onChange={(e) => setConfirmId(e.target.value)} autoComplete="off" />
        {remove.isError && <Notice tone="err">{errorMessage(remove.error)}</Notice>}
      </Modal>
    </div>
  );
}
