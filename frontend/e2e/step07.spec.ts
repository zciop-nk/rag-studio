import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// STEP 07 화면: P15 실험 비교 — 실제 백엔드, 조건 고정·차이 검정(95% 구간)·Pareto·승인 후 적용·되돌리기
const WIDTHS = [1280, 1440, 1920] as const;
const SHOTS = "../docs/screenshots/step07";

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

test.describe.configure({ mode: "serial", timeout: 120_000 }); // 평가 작업은 공용 큐를 거친다
let pid = "";
let devCount = 0;

test("준비: 자료·스냅샷·색인·버전 2개(v1 기본, v2 좁은 검색)·잠긴 평가셋", async ({ page }) => {
  test.setTimeout(180_000);
  const api = page.request;
  pid = (await (await api.post("/api/v1/projects", { data: { name: "STEP 07 실험 E2E", template_id: "builtin-hybrid" } })).json()).data.id;
  // 잠긴 평가셋은 자동으로 split된다. 충분한 독립 문항으로 dev 비교를 검증한다.
  const facts = [
    [
      "휴가.md",
      "연차 휴가는 1년에 며칠인가요?",
      "직원은 매년 15일의 연차 유급휴가를 받는다."
    ],
    [
      "휴가.md",
      "연차 신청은 언제까지 하나요?",
      "연차는 하루 전까지 신청한다."
    ],
    [
      "휴가.md",
      "반차 사용 시간은 얼마인가요?",
      "반차는 4시간 단위로 사용한다."
    ],
    [
      "휴가.md",
      "안식 휴가의 근속 요건은 무엇인가요?",
      "10년 근속 직원은 안식 휴가를 신청할 수 있다."
    ],
    [
      "휴가.md",
      "경조사 휴가 신청에 필요한 서류는 무엇인가요?",
      "경조사 휴가는 증빙 서류를 제출해야 한다."
    ],
    [
      "휴가.md",
      "가족 돌봄 휴가를 승인하는 담당자는 누구인가요?",
      "가족 돌봄 휴가는 인사팀이 승인한다."
    ],
    [
      "휴가.md",
      "미사용 연차는 이월되나요?",
      "미사용 연차는 다음 해로 이월하지 않는다."
    ],
    [
      "휴가.md",
      "병가 신청은 어디에서 하나요?",
      "병가 신청은 전자결재 시스템에서 한다."
    ],
    [
      "출장.md",
      "국내 출장 숙박비 한도는 얼마인가요?",
      "국내 출장 숙박비는 1박 12만 원 한도에서 실비로 정산한다."
    ],
    [
      "출장.md",
      "자가용 교통비 지급 기준은 무엇인가요?",
      "자가용 교통비는 km당 250원을 지급한다."
    ],
    [
      "출장.md",
      "일비는 하루 얼마인가요?",
      "일비는 하루 2만 원이다."
    ],
    [
      "출장.md",
      "정산 서류 제출 기한은 언제인가요?",
      "출장비 정산 서류는 복귀 후 7일 이내에 제출한다."
    ],
    [
      "출장.md",
      "항공권 예매는 어느 부서가 담당하나요?",
      "항공권 예매는 총무팀이 담당한다."
    ],
    [
      "출장.md",
      "해외 출장 시 보험 가입은 필수인가요?",
      "해외 출장자는 여행자 보험에 가입해야 한다."
    ],
    [
      "출장.md",
      "법인 카드 영수증은 어떻게 보관하나요?",
      "법인 카드 영수증은 정산 완료까지 보관한다."
    ]
  ];
  const docs: Record<string, string> = {};
  for (const [name, , quote] of facts) docs[name] = (docs[name] ?? `# ${name}\n`) + `\n${quote}\n`;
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
  for (const n of spec.nodes) if (n.type === "index.dense") n.params.embedder = "hash";
  expect((await api.put(`/api/v1/projects/${pid}/pipelines/default/draft`, { data: spec, headers: { "If-Match": String(draft.etag) } })).ok()).toBe(true);
  await api.post(`/api/v1/projects/${pid}/indexes`, { data: {} });
  await expect
    .poll(async () => {
      const jobs = (await (await api.get(`/api/v1/projects/${pid}/jobs`)).json()).data as { kind: string; status: string }[];
      return jobs.find((j) => j.kind === "index.build")?.status;
    }, { timeout: 90_000 })
    .toBe("succeeded");
  const v1 = (await (await api.post(`/api/v1/projects/${pid}/pipelines/default/versions`, { data: { note: "기본" } })).json()).data.id;
  await api.post(`/api/v1/projects/${pid}/pipelines/default/versions/${v1}:activate`);
  const cur = (await (await api.get(`/api/v1/projects/${pid}/pipelines/default/draft`)).json()).data;
  for (const n of cur.spec.nodes) {
    if (n.id === "bm25" || n.id === "dense") n.params.k = 1;
    if (n.id === "fuse") n.params.top = 1;
  }
  expect((await api.put(`/api/v1/projects/${pid}/pipelines/default/draft`, { data: cur.spec, headers: { "If-Match": String(cur.etag) } })).ok()).toBe(true);
  await api.post(`/api/v1/projects/${pid}/pipelines/default/versions`, { data: { note: "좁게" } });
  const did = (await (await api.post(`/api/v1/projects/${pid}/datasets`, { data: { name: "기준" } })).json()).data.id;
  const csv = "question,answerable,type,gold_doc,gold_quote\n" + facts.map(([name, question, quote]) => `${question},true,fact,${name},${quote}`).join("\n");
  expect((await (await api.post(`/api/v1/projects/${pid}/datasets/${did}:import`, { data: { format: "csv", text: csv } })).json()).data.added).toBe(facts.length);
  for (const c of (await (await api.get(`/api/v1/projects/${pid}/datasets/${did}/cases`)).json()).data) {
    await api.patch(`/api/v1/projects/${pid}/cases/${c.id}`, { data: { review_status: "reviewed" } });
  }
  const freeze = await api.post(`/api/v1/projects/${pid}/datasets/${did}:freeze`);
  expect(freeze.ok()).toBe(true);
  const locked = (await freeze.json()).data.frozen;
  devCount = locked.splits.dev;
  expect(devCount).toBeGreaterThanOrEqual(2);
  expect(locked.splits.test).toBeGreaterThan(0);
});

test("P15: 실험 만들기 → 후보 2개 → 차이 검정(95% 구간·작은 표본) → Pareto → 승인 후 적용 → 되돌리기", async ({ page }) => {
  await page.goto(`/projects/${pid}/experiments`);
  await expect(page.getByRole("heading", { name: "실험", exact: true })).toBeVisible();
  await expect(page.getByText("아직 실험이 없어요")).toBeVisible();
  await page.getByRole("button", { name: "새 실험" }).click();
  await expect(page.getByLabel("split", { exact: true })).toHaveValue("dev");
  await expect(page.getByLabel("split", { exact: true }).locator('option[value="test"]')).toHaveCount(0);
  await page.getByRole("button", { name: "실험 만들기" }).click();
  await expect(page.getByLabel("고정 조건")).toContainText("평가셋 v1");

  const pick = page.getByLabel("후보로 추가할 버전");
  await pick.selectOption({ index: 1 });
  await page.getByRole("button", { name: "후보 추가" }).click();
  await expect(page.getByRole("cell", { name: /^A/ })).toBeVisible();
  await pick.selectOption({ index: 1 });
  await page.getByRole("button", { name: "후보 추가" }).click();
  await expect(page.getByText("완료", { exact: true })).toHaveCount(2, { timeout: 60_000 });
  await expect(page.getByText(`평가 ${devCount} / ${devCount}`).first()).toBeVisible(); // dev 전체 분모
  await expect(page.getByLabel("품질-지연 산점도")).toBeVisible();

  await page.getByRole("button", { name: "차이 검정" }).click();
  await expect(page.getByText(/95% 구간 \[/)).toBeVisible();
  await expect(page.getByText(`비교 문항이 ${devCount}개로 적어요`, { exact: false })).toBeVisible();
  await axeCritical(page, "P15");
  await shots(page, "P15");

  // 활성(v1)이 아닌 후보를 적용 → 확인 모달 → 적용 → 이전 버전으로 되돌리기
  const row = page.getByRole("row").filter({ has: page.getByRole("button", { name: "적용…", disabled: false }) }).first();
  await row.getByRole("button", { name: "적용…" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/잠긴 test split으로는 아직 평가하지 않았어요/)).toBeVisible();
  await dialog.getByRole("button", { name: "적용", exact: true }).click();
  await expect(page.getByText(/을 활성 버전으로 적용했어요/)).toBeVisible();
  await page.getByRole("button", { name: /이전 버전 v1로 되돌리기/ }).click();
  await expect(page.getByText("이전 활성 버전으로 되돌렸어요")).toBeVisible();
});

test("P06: 설정 차이·같은 조건 결과 → 되돌리기는 새 버전 · P01: 같은 조건일 때만 수치 변화 문장", async ({ page }) => {
  await page.goto(`/projects/${pid}/builder/versions`);
  await expect(page.getByRole("heading", { name: "버전 비교" })).toBeVisible();
  await expect(page.getByText("설정 변경").first()).toBeVisible();
  await expect(page.getByRole("cell", { name: /fuse · params\.top/ })).toBeVisible();
  // P15에서 두 버전 모두 같은 조건으로 평가됨 → 결과 비교 표 + 실험 링크
  await expect(page.getByText(/조건: 평가셋 .* k=5/)).toBeVisible();
  await expect(page.getByRole("link", { name: /검색 방식 비교/ })).toBeVisible();
  await axeCritical(page, "P06");
  await shots(page, "P06");

  const before = (await (await page.request.get(`/api/v1/projects/${pid}/pipelines/default/versions`)).json()).data.length;
  await page.getByRole("button", { name: /로 되돌리기$/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "새 버전으로 되돌리기" }).click();
  await expect(page.getByText(/v3을 새 활성 버전으로 만들었어요/)).toBeVisible();
  const after = (await (await page.request.get(`/api/v1/projects/${pid}/pipelines/default/versions`)).json()).data;
  expect(after.length).toBe(before + 1); // 이력을 지우지 않는다
  expect(after.find((v: { seq: number }) => v.seq === 3).active).toBe(true);

  await page.goto(`/projects/${pid}`);
  await expect(page.getByRole("region", { name: "지금 할 일" })).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "실행 기록으로 확인한 준비 단계" })).toBeVisible();
  await expect(page.getByRole("button", { name: "실제 질문으로 확인" })).toBeVisible();
  await expect(page.getByText(/의 Recall@5는 이전 평가\(v\d\)보다 .*(으로 같아요|→)/)).toBeVisible();
  await expect(page.getByText("활성 버전 v3", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: /^이전 평가 eval_/ })).toBeVisible();
  await axeCritical(page, "P01");
  await shots(page, "P01");
});
