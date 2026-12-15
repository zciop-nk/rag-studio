import { describe, expect, it } from "vitest";
import { parseTableQuestion } from "./questionPlan";

describe("table question plan",()=>{
  it("uses exact header names and a visible grouped calculation",()=>{
    expect(parseTableQuestion('"지역"별 "매출" 합계, 조건 "연도" = "2026"',["지역","매출","연도"])).toEqual({
      operation:"sum",column:"매출",group_by:"지역",filters:[{column:"연도",op:"eq",value:"2026"}],
    });
  });
  it("does not silently ignore unsupported conditions",()=>{
    expect(()=>parseTableQuestion('"매출" 합계 또는 평균',["매출"])).toThrow();
    expect(()=>parseTableQuestion('"없는 열" 합계',["매출"])).toThrow();
    expect(()=>parseTableQuestion('"매출" 개수',["매출"])).toThrow();
  });
});
