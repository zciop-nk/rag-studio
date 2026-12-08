import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function shots(page: Page, name: string) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.filter((v) => v.impact === "critical").map((v) => v.id)).toEqual([]);
  for (const width of [1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.screenshot({ path: `../docs/screenshots/step12/${name}-${width}.png`, fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("STEP12: 실제 환경 진단·설정·백업 다운로드·새 프로젝트 복원", async ({ page }) => {
  test.setTimeout(180_000);
  const api = page.request;
  const pid = (await (await api.post("/api/v1/projects:sample")).json()).data.id;
  const base = `/api/v1/projects/${pid}`;
  await expect.poll(async () => {
    const docs = (await (await api.get(base + "/sources")).json()).data as { status: string }[];
    return docs.length > 0 && docs.every((d) => d.status === "parsed");
  }, { timeout: 90_000 }).toBe(true);
  await page.goto("/settings/library");
  const e5 = page.locator("section").filter({ hasText: "Multilingual E5 Small (ONNX Q8)" });
  const cross = page.locator("section").filter({ hasText: "MS MARCO MiniLM L6 v2" });
  await expect(e5.getByText("설치 필요", { exact: true })).toBeVisible();
  await expect(cross.getByText("설치 필요", { exact: true })).toBeVisible();
  await shots(page, "ST03");
  await page.goto("/settings/database");
  await page.getByRole("button", { name: "무결성 검사" }).click();
  await expect(page.getByText("정상", { exact: true })).toHaveCount(2);
  await shots(page, "ST04");
  await page.goto("/settings/compute");
  await page.getByLabel("ONNX 임베딩 배치 크기").fill("16");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("실행 설정을 저장했어요.")).toBeVisible();
  await shots(page, "ST05");
  await page.goto("/settings/system");
  await page.getByRole("button", { name: "환경 진단 실행" }).click();
  await expect(page.getByText("쓰기 권한·한글 경로", { exact: true })).toBeVisible();
  await shots(page, "ST10");
  await page.goto(`/projects/${pid}/settings`);
  await page.getByLabel("원문이 포함된 파일을 이 PC에 저장하는 것을 확인했어요.").check();
  await page.getByRole("button", { name: "백업 만들기", exact: true }).click();
  await expect(page.getByText("백업을 만들었어요.")).toBeVisible();
  await page.goto("/settings/storage");
  await expect(page.getByRole("button", { name: "복원…" }).first()).toBeVisible();
  await shots(page, "ST08");
  await page.getByRole("button", { name: "복원…" }).first().click();
  await page.getByLabel("복원 내용을 확인했어요.").check();
  await page.getByRole("button", { name: "새 프로젝트에 복원" }).click();
  await expect(page).toHaveURL(/\/projects\/prj_/);
  expect(page.url()).not.toContain(pid);
  expect((await api.get(base)).ok()).toBeTruthy();
});
