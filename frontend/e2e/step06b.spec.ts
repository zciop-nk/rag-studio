import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// STEP 06 화면(2): P12 평가 실행 설정 · P13 평가 결과 리포트 · P14 실패 케이스 분석 — 실제 백엔드, 유료 호출 없음
const WIDTHS = [1280, 1440, 1920] as const;
const SHOTS = "../docs/screenshots/step06";

async function axeCritical(page: Page, label: string) {
  const res = await new AxeBuilder({ page }).analyze();
  expect(res.violations.filter((v) => v.impact === "critical").map((v) => `${label}: ${v.id}`)).toEqual([]);
}

async function shots(page: Page, name: string) {
  for (const w of WIDTHS) {
    await page.setViewportSize({ width: w, height: 900 });
    await page.screenshot({ path: `${SHOTS}/${name}-${w}.png`, fullPage: true });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `${name} ${w}px 가로 넘침`).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test.describe.configure({ mode: "serial", timeout: 120_000 }); // 평가 작업도 공용 큐를 거친다
let pid = "";

test("준비: 자료·스냅샷·추출형 답변 구성·색인·활성 버전·검수된 평가셋", async ({ page }) => {
  test.setTimeout(180_000); // 공용 작업 큐(FIFO) 대기 허용
  const api = page.request;
  pid = (await (await api.post("/api/v1/projects", { data: { name: "STEP 06 평가 E2E", template_id: "builtin-hybrid" } })).json()).data.id;
  const docs: Record<string, string> = {
    "휴가.md": "# 휴가\n직원은 매년 15일의 연차 유급휴가를 받는다.\n\n## 신청\n연차는 하루 전까지 신청한다.",
    "출장.md": "# 출장비\n국내 출장 숙박비는 1박 12만 원 한도에서 실비로 정산한다.",
  };
  for (const [name, text] of Object.entries(docs)) {
    await api.post(`/api/v1/projects/${pid}/sources`, { multipart: { files: { name, mimeType: "text/markdown", buffer: Buffer.from(text) } } });
  }
  await expect
    .poll(async () => {
      const r = await api.get(`/api/v1/projects/${pid}/sources`);
      if (!r.ok()) return `HTTP ${r.status()}`;
      const d = (await r.json()).data as { status: string }[];
      return d.length === 2 && d.every((x) => x.status === "parsed");
    }, { timeout: 90_000 })
    .toBe(true);
  await api.post(`/api/v1/projects/${pid}/snapshots`, { data: { chunk_config: { max_chars: 200 } } });
  await expect.poll(async () => (await (await api.get(`/api/v1/projects/${pid}/snapshots`)).json()).data?.length, { timeout: 60_000 }).toBe(1);
  const draft = (await (await api.get(`/api/v1/projects/${pid}/pipelines/default/draft`)).json()).data;
  const spec = draft.spec;
  spec.nodes.push({ id: "ans", type: "answer.extractive", params: {} });
  spec.edges.push(["q", "ans"], ["fuse", "ans"]);
  spec.lanes.online.push("ans");
  for (const n of spec.nodes) if (n.type === "index.dense") n.params.embedder = "hash";
  expect((await api.put(`/api/v1/projects/${pid}/pipelines/default/draft`, { data: spec, headers: { "If-Match": String(draft.etag) } })).ok()).toBe(true);
  await api.post(`/api/v1/projects/${pid}/indexes`, { data: {} });
  await expect
    .poll(async () => {
      const jobs = (await (await api.get(`/api/v1/projects/${pid}/jobs`)).json()).data as { kind: string; status: string }[];
      return jobs.find((j) => j.kind === "index.build")?.status;
    }, { timeout: 90_000 })
    .toBe("succeeded");
  const vid = (await (await api.post(`/api/v1/projects/${pid}/pipelines/default/versions`, { data: { note: "E2E" } })).json()).data.id;
  await api.post(`/api/v1/projects/${pid}/pipelines/default/versions/${vid}:activate`);
  const did = (await (await api.post(`/api/v1/projects/${pid}/datasets`, { data: { name: "기준" } })).json()).data.id;
  const csv =
    "question,answerable,type,gold_doc,gold_quote\n" +
    "연차 휴가는 1년에 며칠인가요?,true,fact,휴가.md,직원은 매년 15일의 연차 유급휴가를 받는다.\n" +
    "출장 숙박비 한도는 얼마인가요?,true,table,출장.md,국내 출장 숙박비는 1박 12만 원 한도에서 실비로 정산한다.\n" +
    "회사 주차장 요금은 얼마인가요?,false,unanswerable,,\n";
  const imp = (await (await api.post(`/api/v1/projects/${pid}/datasets/${did}:import`, { data: { format: "csv", text: csv } })).json()).data;
  expect(imp.added).toBe(3);
  for (const c of (await (await api.get(`/api/v1/projects/${pid}/datasets/${did}/cases`)).json()).data) {
    await api.patch(`/api/v1/projects/${pid}/cases/${c.id}`, { data: { review_status: "reviewed" } });
  }
});

test("P12: 실행 전 점검(분모·차단 사유) → 실행 · P13: 분모가 점검과 같은 리포트", async ({ page }) => {
  await page.goto(`/projects/${pid}/evaluations`);
  await expect(page.getByRole("heading", { name: "평가", exact: true })).toBeVisible();
  await expect(page.getByText("아직 평가가 없어요")).toBeVisible();
  await page.getByRole("button", { name: "새 평가" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("✓ 문항 3 · 정답 근거 있는 문항 2 (검색 지표 분모)")).toBeVisible();
  await expect(drawer.getByText(/답 없음 문항 1개는 검색 지표에서 빠지고/)).toBeVisible();

  // 기본 select semantics 유지: 브라우저 지원 시 열린 picker까지 디자인 적용
  const splitSelect = drawer.getByLabel("split", { exact: true });
  await expect(splitSelect).toBeVisible();
  const customizable = await page.evaluate(() => CSS.supports("appearance", "base-select"));
  if (customizable) {
    await splitSelect.click();
    await expect.poll(() => splitSelect.evaluate(el => el.matches(":open"))).toBe(true);
    await page.screenshot({ path: `${SHOTS}/P12-open-select.png` });
    await page.keyboard.press("Escape");
    await expect(drawer).toBeVisible();
    await expect.poll(() => splitSelect.evaluate(el => el.matches(":open"))).toBe(false);
    await expect(splitSelect).toBeFocused();
  }
  // test split은 최종 확인 전 실행 차단
  await drawer.getByLabel("split", { exact: true }).selectOption("test");
  await expect(drawer.getByText(/test split은 최종 평가예요/)).toBeVisible();
  await expect(drawer.getByRole("button", { name: "평가 실행" })).toBeDisabled();
  await drawer.getByLabel("split", { exact: true }).selectOption({ label: "전체(검수 완료 · test 제외)" });

  await drawer.getByRole("radio", { name: "답변까지" }).click();
  await expect(drawer.getByRole("button", { name: /보류 정확도/ })).toHaveAttribute("aria-pressed", "true");
  await expect(drawer.getByRole("button", { name: /근거 충실성/ })).toBeVisible();
  await expect(drawer.getByRole("button", { name: "평가 실행" })).toBeEnabled();
  await drawer.getByLabel("로컬 반복 연산 재사용 (실험 가속)").check();
  await drawer.getByLabel("이전 평가의 검색 순위 캐시도 재사용").check();
  await axeCritical(page, "P12");
  await shots(page, "P12");
  await drawer.getByRole("button", { name: "평가 실행" }).click();

  await expect(page.getByRole("heading", { name: "평가 결과" })).toBeVisible();
  const tiles = page.getByLabel("요약 지표");
  await expect(tiles.getByText("평가 2 / 3 · 제외 1").first()).toBeVisible({ timeout: 30_000 }); // 점검 분모 = 결과 분모
  await expect(tiles.getByText("3 / 3", { exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "사실", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Markdown 보고서" })).toHaveAttribute("href", /report\.md$/);
  await page.getByRole("button", { name: "종합 평가 기준 열기" }).click();
  await page.locator("#composite-ndcg").fill("70");
  await page.locator("#composite-recall").fill("30");
  await page.getByRole("button", { name: "종합 점수 계산" }).click();
  await expect(page.getByText(/자체 점수: [0-9.]+ \/ 100/)).toBeVisible();
  await axeCritical(page, "P13");
  await shots(page, "P13");
});

test("P14: 시간 초과로 실패한 문항 → 원인 가설·확정 → 리포트에 '확정' 반영", async ({ page }) => {
  await page.goto(`/projects/${pid}/evaluations?new=1`);
  const drawer = page.getByRole("dialog");
  await drawer.getByLabel("문항당 제한 시간(초)").fill("0.000001");
  await expect(drawer.getByRole("button", { name: "평가 실행" })).toBeEnabled();
  await drawer.getByRole("button", { name: "평가 실행" }).click();
  await expect(page.getByRole("heading", { name: "평가 결과" })).toBeVisible();
  await expect(page.getByRole("link", { name: "실패 3건 보기" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel("요약 지표").getByText("평가 2 / 3 · 실패 2건 0점 · 제외 1").first()).toBeVisible(); // 실패는 0점, 답 없음은 제외
  await page.getByRole("link", { name: "실패 3건 보기" }).click();

  await expect(page.getByRole("heading", { name: /“.+”/ })).toBeVisible();
  await expect(page.getByText("시스템 오류").first()).toBeVisible();
  await expect(page.getByText(/실행 실패: TIMEOUT/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "다음 실패 ▶" })).toBeEnabled();
  await page.getByLabel("이 케이스의 원인으로 확정").selectOption("system_error");
  await page.getByLabel("메모").fill("제한 시간을 너무 짧게 잡음");
  await page.getByRole("button", { name: "원인 확정·메모 저장" }).click();
  await expect(page.getByText(/리포트 집계에 ‘확정’으로 반영돼요/)).toBeVisible();
  await axeCritical(page, "P14");
  await shots(page, "P14");

  await page.getByRole("link", { name: /^eval_/ }).first().click();
  await expect(page.getByText("(확정 1)")).toBeVisible();
});
