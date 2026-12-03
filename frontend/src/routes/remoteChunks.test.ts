import { describe, expect, it, vi } from "vitest";
import { advanceUntilStopped } from "./remoteChunks";

describe("탭 기반 원격 작업", () => {
  it("문항별 요청을 직렬 호출하고 완료에서 멈춘다", async () => {
    const advance = vi.fn().mockResolvedValueOnce({ job_id: "job", status: "running", done: 1, total: 2 })
      .mockResolvedValueOnce({ job_id: "job", status: "succeeded", done: 2, total: 2 });
    const report = vi.fn();
    expect((await advanceUntilStopped(advance, () => false, report))?.status).toBe("succeeded");
    expect(advance).toHaveBeenCalledTimes(2);
    expect(report).toHaveBeenCalledTimes(2);
  });
  it("일시 정지와 네트워크 실패 후 자동 추가 요청을 보내지 않는다", async () => {
    let stop = false;
    const advance = vi.fn(async () => { stop = true; return { job_id: "job", status: "running" }; });
    await advanceUntilStopped(advance, () => stop, vi.fn());
    expect(advance).toHaveBeenCalledTimes(1);
    const failed = vi.fn().mockRejectedValue(new Error("network"));
    await expect(advanceUntilStopped(failed, () => false, vi.fn())).rejects.toThrow("network");
    expect(failed).toHaveBeenCalledTimes(1);
  });
});
