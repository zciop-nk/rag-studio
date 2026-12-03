import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function shots(page: Page, name: string) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "critical").map((v) => v.id)).toEqual([]);
  for (const width of [1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.screenshot({ path: `../docs/screenshots/step11/${name}-${width}.png`, fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("STEP11: 추천 구성·도움말·세 후보 실제 비교·리포트 지표 일치", async ({ page }) => {
  test.setTimeout(180_000);
  const api = page.request;
  const pid = (await (await api.post("/api/v1/projects:sample")).json()).data.id;
  const base = `/api/v1/projects/${pid}`;
  await expect.poll(async () => {
    const docs = (await (await api.get(`${base}/sources`)).json()).data as { status: string }[];
    return docs.length > 0 && docs.every((d) => d.status === "parsed");
  }, { timeout: 90_000 }).toBe(true);
  expect((await api.post(`${base}/snapshots`, { data: {} })).ok()).toBeTruthy();
  await expect.poll(async () => (await (await api.get(`${base}/snapshots`)).json()).data.length, { timeout: 60_000 }).toBe(1);
  const did = (await (await api.post(`${base}/datasets`, { data: { name: "학습 기준" } })).json()).data.id;
  expect((await api.post(`${base}/datasets/${did}:import-sample`)).ok()).toBeTruthy();
  for (const c of (await (await api.get(`${base}/datasets/${did}/cases`)).json()).data) {
    expect((await api.patch(`${base}/cases/${c.id}`, { data: { review_status: "reviewed" } })).ok()).toBeTruthy();
  }
  expect((await api.post(`${base}/datasets/${did}:freeze`)).ok()).toBeTruthy();
  await page.goto(`/projects/${pid}/sources`);
  await page.getByRole("link", { name: "추천 구성 보기" }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByText(/규칙 기반 출발점/)).toBeVisible();
  await expect(modal.getByRole("radio")).toHaveCount(3);
  await modal.getByLabel("공모전·프로그램 목적과 해결할 문제").fill("프린터 매뉴얼 오류 코드와 후속 질문");
  await modal.getByLabel("주요 과업").selectOption("technical");
  await modal.getByRole("button", { name: "목적 분석 및 설계 추천" }).click();
  await expect(modal.getByText("추천 과업 · 기술지원·매뉴얼")).toBeVisible();
  await expect(modal.getByText(/앞뒤 청크 확장/)).toBeVisible();
  await modal.getByLabel("PC 자원 (직접 선택)").selectOption("low");
  await expect(modal.getByRole("radio", { name: /빠른 시작/ })).toBeChecked();
  await shots(page, "P04-W");
  await modal.getByRole("button", { name: "선택한 구성으로 시작" }).click();
  await expect(page.getByText(/저장하지 않은 변경 있음/)).toBeVisible();
  await page.getByLabel("노드 선택").selectOption("bm25");
  await page.getByRole("button", { name: "후보 수 (Top-K) 도움말", exact: true }).click();
  const help = page.getByRole("dialog");
  await expect(help.getByText(/아직 해당 지표의 평가 결과가 없어요/)).toBeVisible();
  await shots(page, "G05");
  await help.getByRole("button", { name: "개념 도움말 닫기" }).click();
  await page.getByRole("button", { name: "초안 저장" }).click();
  await expect(page.getByText(/초안을 저장했어요/)).toBeVisible();
  await page.getByRole("button", { name: "추천 구성", exact: true }).click();
  await expect(page.getByRole("dialog").getByRole("radio")).toHaveCount(3);
  await page.getByRole("button", { name: "세 구성 모두 실험으로" }).click();
  await page.getByRole("button", { name: "세 구성 비교 실험 만들기" }).click();
  await expect(page).toHaveURL(/\/experiments\/exp_/);
  await expect(page.getByText("완료", { exact: true })).toHaveCount(3, { timeout: 90_000 });
  const expId = page.url().split("/experiments/")[1].split("?")[0];
  const exp = (await (await api.get(`${base}/experiments/${expId}`)).json()).data;
  const eid = exp.candidates[0].evaluation_id;
  const report = (await (await api.get(`${base}/evaluations/${eid}`)).json()).data;
  await page.goto(`/projects/${pid}/evaluations/${eid}`);
  const tile = page.getByLabel("요약 지표").locator(".metric-tile").filter({ has: page.getByRole("button", { name: "Recall 도움말", exact: true }) });
  const displayed = await tile.locator(".metric-tile__value").textContent();
  await tile.getByRole("button", { name: "Recall 도움말", exact: true }).click();
  await expect(page.getByTestId("help-metric")).toHaveText(displayed ?? "");
  expect(displayed).toBe(report.metrics.recall.value === null ? "—" : report.metrics.recall.value.toFixed(2));
});
