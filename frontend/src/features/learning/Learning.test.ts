import { describe, expect, it } from "vitest";
import { formatMetric } from "./Learning";
import type { MetricResultInfo } from "../../api/client";

const metric: MetricResultInfo = { metric_id: "recall", metric_def_version: "1.0", k: 5, value: 0.625, n: 4, eligible: 4, scored: 4, failed: 0, unsupported: 0, excluded: 0 };
describe("STEP 11 실제 지표 표기", () => {
  it("리포트와 도움말은 동일한 값을 사용하고 미측정·미지원·실패를 구분한다", () => {
    expect(formatMetric(metric)).toBe("0.63");
    expect(formatMetric(null)).toBe("—");
    expect(formatMetric({ ...metric, value: null, eligible: 0, unsupported: 4 })).toBe("N/A");
    expect(formatMetric({ ...metric, value: 0, failed: 4, scored: 0 })).toBe("0.00");
  });
});
