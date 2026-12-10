import { expect, test } from "@playwright/test";

test("자료 업로드부터 주제 추천 및 첫 로컬 RAG 만들기", async ({ page }) => {
  const res = await page.request.post("/api/v1/projects", { data: { name: "간편 RAG E2E" } });
  expect(res.ok()).toBeTruthy();
  const pid = (await res.json()).data.id;
  await page.goto(`/projects/${pid}/sources`);
  await page.getByLabel("자료 파일 선택").setInputFiles({
    name: "manual.txt", mimeType: "text/plain",
    buffer: Buffer.from("프린터 매뉴얼. 오류 E42가 발생하면 전원을 확인하세요. 먼저 전원을 끈 뒤 켜세요."),
  });
  await page.getByRole("button", {name:"추천받고 시작하기"}).click();
  await expect(page.getByText("이 자료로 만들 수 있는 것")).toBeVisible({timeout:30000});
  await expect(page.getByText("문제 해결 도우미", {exact:true})).toBeVisible();
  await page.getByRole("button", {name:"이 목적 사용하기"}).first().click();
  const recovery = page.getByRole("checkbox", {name:"인용 누락 시 로컬 모델로 한 번 다시 답변하기 (실험)"});
  await expect(recovery).toHaveCount(0);
  await page.getByLabel("답변 방식").selectOption("ollama");
  await expect(recovery).not.toBeChecked();
  await recovery.check();
  await page.getByLabel("답변 방식").selectOption("extractive");
  await expect(recovery).toHaveCount(0);
  await page.getByLabel("답변 방식").selectOption("ollama");
  await expect(recovery).not.toBeChecked();
  await page.getByLabel("답변 방식").selectOption("extractive");
  await page.getByRole("button", {name:"자료 준비하기", exact:true}).click();
  await page.getByRole("button", {name:"첫 구성 적용하고 질문하기"}).click({timeout:30000});
  await expect(page).toHaveURL(new RegExp(`/projects/${pid}/playground`));
  await page.getByRole("textbox", {name:"질문", exact:true}).fill("오류 E42가 발생하면 무엇을 확인해야 하나요?");
  await page.getByRole("button", {name:"실행", exact:true}).click();
  await expect(page.locator(".answer")).toContainText("전원", {timeout:30000});
  await expect(page.getByLabel("인용", {exact:true})).toBeVisible();
});
