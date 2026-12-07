import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// STEP 06 화면(1): P10 평가셋 · P11 질문 검수 — 실제 백엔드, 근거는 원문 범위(locator)로 저장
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

test.describe.configure({ mode: "serial" });
let pid = "";

test("준비: 자료·스냅샷", async ({ page }) => {
  test.setTimeout(150_000); // 작업 큐는 모든 E2E가 함께 쓰는 FIFO라 CI에서 앞 작업 뒤로 밀릴 수 있다
  const api = page.request;
  pid = (await (await api.post("/api/v1/projects", { data: { name: "STEP 06 E2E" } })).json()).data.id;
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
  await api.post(`/api/v1/projects/${pid}/snapshots`, { data: {} });
  await expect.poll(async () => (await (await api.get(`/api/v1/projects/${pid}/snapshots`)).json()).data?.length, { timeout: 60_000 }).toBe(1);
});

test("P10: 평가셋 만들기 → CSV 가져오기(누락 행 보고) · P11: 원문에서 근거 선택 → 검수 완료 · 다음", async ({ page }) => {
  await page.goto(`/projects/${pid}/datasets`);
  await expect(page.getByRole("heading", { name: "평가셋" })).toBeVisible();
  await expect(page.getByText("평가셋이 없어요")).toBeVisible();
  await page.getByRole("button", { name: "평가셋 만들기" }).click();
  await expect(page.getByLabel("평가셋", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "질문 가져오기" }).click();
  await page.getByRole("radio", { name: "CSV", exact: true }).click();
  const csv = "question,answerable,type,gold_doc,gold_quote\n출장 숙박비 한도는?,true,fact,출장.md,국내 출장 숙박비는 1박 12만 원 한도에서 실비로 정산한다.\n,true,fact,,\n";
  await page.getByLabel("내용 붙여넣기").fill(csv);
  await page.getByRole("button", { name: "가져오기", exact: true }).click();
  await expect(page.getByText("1개를 추가했어요. 질문 없는 행 1개는 건너뛰었어요.")).toBeVisible();
  await axeCritical(page, "P10 가져오기");
  await page.keyboard.press("Escape");

  // 질문 추가 → P11
  await page.getByRole("button", { name: "＋ 질문 추가" }).click();
  await expect(page.getByRole("heading", { name: "질문 검수" })).toBeVisible();
  await page.getByLabel("질문", { exact: true }).fill("연차 휴가는 1년에 며칠인가요?");
  await page.getByLabel("문서").selectOption({ label: "휴가.md" });
  await page.getByLabel("원문에서 찾기").fill("15일");
  await expect(page.getByText("일치 1곳")).toBeVisible();
  await page.getByRole("button", { name: "이 문장을 근거로 추가" }).click();
  // 검색 결과 목록이 아니라 서버에 저장된 정답 근거만 기다린다.
  await expect(page.locator(".gold-list").getByRole("listitem").filter({ hasText: "직원은 매년 15일의 연차 유급휴가를 받는다." })).toHaveCount(1);
  await expect(page.getByText(/현재 스냅샷 청크 #\d+/)).toBeVisible();
  // 진단: 화면에 매핑이 안 보이면 API 응답을 그대로 남긴다(CI 간헐 실패 원인 확인용)
  {
    const api = page.request;
    const cid = page.url().split("/cases/")[1];
    const snaps = (await (await api.get(`/api/v1/projects/${pid}/snapshots`)).json()).data;
    const kase = (await (await api.get(`/api/v1/projects/${pid}/cases/${cid}`)).json()).data;
    const mapping = await (await api.get(`/api/v1/projects/${pid}/cases/${cid}/mapping?snapshot_id=${snaps[0].id}`)).json();
    const diag = JSON.stringify({ snapRevs: snaps.map((s: { revision_ids: string[] }) => s.revision_ids), gold: kase.gold_locators, mapping });
    expect(mapping.data?.[0]?.status, diag).toBe("ok");
    expect(mapping.data?.[0]?.chunks?.length ?? 0, diag).toBeGreaterThan(0);
  }
  await expect(page.getByText(/현재 스냅샷 청크 #\d+/)).toBeVisible(); // 근거 → 현재 청크 매핑
  await axeCritical(page, "P11");
  await shots(page, "P11");

  // 검수 완료 · 다음 → 다음 미검수(가져온 질문) → 검수 완료 → 남은 미검수 없음이면 P10
  await page.getByRole("button", { name: "검수 완료 · 다음" }).click();
  await expect(page.getByLabel("질문", { exact: true })).toHaveValue("출장 숙박비 한도는?");
  await page.getByRole("button", { name: "검수 완료 · 다음" }).click();
  await expect(page.getByRole("heading", { name: "평가셋" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "검수 완료" })).toHaveCount(2);

  // 근거로 원문 같은 위치를 다시 열 수 있다(완료 기준)
  const api = page.request;
  const ds = (await (await api.get(`/api/v1/projects/${pid}/datasets`)).json()).data[0];
  const cases = (await (await api.get(`/api/v1/projects/${pid}/datasets/${ds.id}/cases`)).json()).data;
  const g = cases.find((c: { question: string }) => c.question.startsWith("연차")).gold_locators[0];
  const back = (await (await api.get(`/api/v1/projects/${pid}/sources/${g.document_id}/revisions/${g.revision_id}/text?start=${g.char_start}&end=${g.char_end}`)).json()).data.text;
  expect(back).toBe("직원은 매년 15일의 연차 유급휴가를 받는다.");

  await page.getByRole("button", { name: "split 나누기" }).click();
  await expect(page.getByText(/검수 완료 문항을 나눴어요/)).toBeVisible();
  await axeCritical(page, "P10");
  await shots(page, "P10");

  // 새 버전으로 잠그기 → v2 편집, v1은 잠김
  await page.getByRole("button", { name: "새 버전으로 잠그기" }).click();
  await expect(page.getByText(/v1을 잠갔어요/)).toBeVisible();
  await page.getByLabel("평가셋", { exact: true }).selectOption({ label: "기준 평가셋 · v1 (잠김)" });
  await expect(page.getByText("잠긴 버전이에요.")).toBeVisible();
  await expect(page.getByRole("button", { name: "＋ 질문 추가" })).toBeDisabled();
});


test("STEP17: 공식 문항 파일 미리보기 및 AI 사전 확인", async ({ page }) => {
  const base = `/api/v1/projects/${pid}`;
  const ds = (await (await page.request.post(`${base}/datasets`, { data: { name: "공식 DEV 검증" } })).json()).data;
  await page.goto(`/projects/${pid}/datasets?ds=${ds.id}`);
  await page.getByRole("button", { name: "질문 가져오기" }).click();
  const modal = page.getByRole("dialog");
  await modal.getByLabel("문항 출처").selectOption("dev");
  await modal.getByLabel("질문 원본 파일 (선택, 5MB)").setInputFiles({
    name: "dev.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("1. 연차는 며칠인가요?\n2. 숙박비 한도는?"),
  });
  await modal.getByRole("button", { name: "변환 미리보기" }).click();
  await expect(modal.getByText("변환 미리보기 · 2개")).toBeVisible();
  expect((await (await page.request.get(`${base}/datasets/${ds.id}/cases`)).json()).data).toHaveLength(0);
  await modal.getByRole("button", { name: "가져오기", exact: true }).click();
  await expect(modal.getByText(/2개를 추가했어요/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText(/공식 평가셋 · 원본 ID/)).toBeVisible();
  await page.getByRole("button", { name: "목적별 AI 질문 생성" }).click();
  const ai = page.getByRole("dialog");
  await ai.getByLabel("RAG 목적 및 평가 요구사항").fill("사내 규정 검증");
  await expect(ai.getByRole("button", { name: "AI 문항 생성·보완" })).toBeDisabled();
  await ai.getByRole("button", { name: "호출 조건 확인" }).click();
  await expect(ai.getByText(/실행 조건 · 사전 확인/)).toBeVisible();
  await expect(ai.getByText(/보완 2문항/)).toBeVisible();
  await expect(ai.getByRole("button", { name: "AI 문항 생성·보완" })).toBeEnabled();
  // 실제 외부 모델을 호출하지 않고 UI 승인 경계까지만 검증한다.
  await axeCritical(page, "STEP17 AI 승인");
  await page.keyboard.press("Escape");
});


test("STEP17: 자체 출제 프로필과 자동 배치 사전 확인", async ({ page }) => {
  const base = `/api/v1/projects/${pid}`;
  const ds = (await (await page.request.post(`${base}/datasets`, { data: { name: "자동 출제 조건 확인" } })).json()).data;
  await page.goto(`/projects/${pid}/datasets?ds=${ds.id}`);
  await page.getByRole("button", { name: "목적별 AI 질문 생성" }).click();
  const ai = page.getByRole("dialog");
  await ai.getByLabel("RAG 목적 및 평가 요구사항").fill("규정 및 보류 검증");
  await ai.getByLabel("출제 프로필").selectOption("robustness");
  await ai.getByRole("button", { name: "호출 조건 확인" }).click();
  await expect(ai.getByText("자료 자동 배치 생성")).toBeVisible();
  await expect(ai.getByRole("button", { name: "자동 배치 시작" })).toBeDisabled();
  await ai.getByLabel("선택 자료 범위와 최대 배치·비용 한도 내 반복 호출을 확인했어요.").check();
  await expect(ai.getByRole("button", { name: "자동 배치 시작" })).toBeEnabled();
  await ai.getByLabel("최대 배치 수 (1~100)").fill("3");
  await expect(ai.getByRole("button", { name: "자동 배치 시작" })).toBeDisabled();
  await axeCritical(page, "STEP17 자동 배치 승인");
  await page.keyboard.press("Escape");
});
