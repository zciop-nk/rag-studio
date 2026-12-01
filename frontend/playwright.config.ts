import { defineConfig } from "@playwright/test";

// 실제 백엔드(rag-studio)가 빌드된 화면을 제공하는 상태로 E2E를 돈다. mock 없음.
const PORT = 8790;

export default defineConfig({
  testDir: "./e2e",
  outputDir: "./e2e-results",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "ko-KR",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `uv run python ../scripts/e2e_server.py ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: "pipe",
    stderr: "pipe",
  },
});
