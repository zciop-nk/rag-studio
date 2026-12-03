import { describe, expect, it } from "vitest";
import { resolveTheme } from "./ThemeSync";

describe("테마 결정", () => {
  it("명시적 선택이 시스템보다 우선하고 시스템 설정을 따른다", () => {
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
  });
});
