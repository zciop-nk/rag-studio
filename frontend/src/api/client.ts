// API 클라이언트. 응답 계약: 성공 { data, request_id? } · 오류 { error: { code, message, stage, retryable, request_id } }
// 타입은 STEP 02부터 OpenAPI → openapi-typescript로 생성한다.

export interface ApiErrorBody {
  code: string;
  message: string;
  stage?: string | null;
  retryable: boolean;
  request_id: string;
}

export class ApiError extends Error {
  readonly body: ApiErrorBody;
  readonly status: number;
  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.body = body;
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/v1${path}`, { ...init, headers: { Accept: "application/json", ...init?.headers } });
  const json = await res.json();
  if (!res.ok) throw new ApiError(res.status, json.error as ApiErrorBody);
  return json.data as T;
}

export interface Health {
  ok: boolean;
  mode: "local" | "vercel";
  db: string;
}
