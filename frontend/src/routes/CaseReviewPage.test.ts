import { describe, expect, it } from "vitest";
import { sentenceAround } from "./CaseReviewPage";

describe("sentenceAround: 찾은 위치를 문장 경계까지 넓힌다", () => {
  const text = "# 휴가\n직원은 매년 15일의 연차를 받는다. 신청은 하루 전까지 한다.";
  it("일치가 문장 가운데 있으면 그 문장 전체(앞뒤 공백 제외)", () => {
    const at = text.indexOf("15일");
    const r = sentenceAround(text, at, 3);
    expect(text.slice(r.start, r.end)).toBe("직원은 매년 15일의 연차를 받는다.");
  });
  it("둘째 문장도 앞 공백 없이", () => {
    const r = sentenceAround(text, text.indexOf("하루"), 2);
    expect(text.slice(r.start, r.end)).toBe("신청은 하루 전까지 한다.");
  });
});
