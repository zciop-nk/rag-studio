// 상태 → 배지 색·문구 (파랑=진행, 초록=완료, 주황=확인 필요, 빨강=실패. 글자를 항상 함께 쓴다)
import type { JobStatus, ParseStatus } from "../api/client";
import type { Tone } from "./ui";

export const PARSE_STATUS: Record<ParseStatus, { tone: Tone; label: string }> = {
  pending: { tone: "progress", label: "처리 중" },
  parsed: { tone: "ok", label: "완료" },
  needs_ocr: { tone: "warn", label: "OCR 필요" },
  error: { tone: "err", label: "오류" },
};

export const JOB_STATUS: Record<JobStatus, { tone: Tone; label: string }> = {
  queued: { tone: "progress", label: "대기" },
  running: { tone: "progress", label: "실행 중" },
  succeeded: { tone: "ok", label: "완료" },
  partial: { tone: "warn", label: "부분 성공" },
  failed: { tone: "err", label: "실패" },
  cancelled: { tone: "neutral", label: "취소됨" },
  interrupted: { tone: "warn", label: "중단됨" },
};

export const JOB_KIND: Record<string, string> = {
  ingest: "자료 처리",
  "snapshot.create": "스냅샷 만들기",
  "index.build": "색인 만들기",
  "evaluation.run": "평가 실행",
  "export.build": "내보내기 생성",
  "export.verify": "독립 실행 검증",
};

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function formatTime(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "medium" }) : "—";
}
