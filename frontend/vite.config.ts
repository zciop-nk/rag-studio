import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// 개발: Vite(5173) → FastAPI(8765) 프록시. 배포: FastAPI가 dist를 제공한다(ADR 0001).
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8765" },
    fs: { allow: [".."] },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
