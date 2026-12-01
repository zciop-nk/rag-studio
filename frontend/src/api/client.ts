// API 클라이언트. 응답 계약: 성공 { data } · 오류 { error: { code, message, stage, retryable, request_id, details } }

export interface ApiErrorBody {
  code: string;
  message: string;
  stage?: string | null;
  retryable: boolean;
  request_id: string;
  details?: Record<string, unknown> | null;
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

const NETWORK_MESSAGE = "백엔드에 연결하지 못했어요. rag-studio가 실행 중인지 확인하세요.";

async function request<T>(method: string, path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      headers: { Accept: "application/json", ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, { code: "NETWORK", message: NETWORK_MESSAGE, retryable: true, request_id: "-" });
  }
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (json?.error as ApiErrorBody | undefined) ?? {
      code: "HTTP_ERROR",
      message: `요청이 실패했어요 (${res.status})`,
      retryable: res.status >= 500,
      request_id: res.headers.get("X-Request-ID") ?? "-",
    };
    throw new ApiError(res.status, err);
  }
  return json.data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) => request<T>("POST", path, body ?? {}, headers),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
};

/** 하위 호환: STEP 01 셸에서 쓰던 이름 */
export const apiGet = api.get;

export function errorMessage(e: unknown): string {
  return e instanceof ApiError ? e.body.message : NETWORK_MESSAGE;
}

// ---------------------------------------------------------------- 타입 (backend domain 모델과 같은 모양)

export interface Health {
  ok: boolean;
  mode: "local" | "vercel";
  db: string;
}

export interface SystemInfo {
  app_version: string;
  schema_version: number;
  mode: "local" | "vercel";
  python: string;
  os: string;
  db_dialect: string;
}

export type ProjectMode = "build" | "evaluate" | "template";
export type ProjectLanguage = "ko" | "en" | "mixed";

export interface Project {
  id: string;
  name: string;
  modes: ProjectMode[];
  language: ProjectLanguage;
  budget_limit: number;
  settings: Record<string, unknown>;
  is_sample: boolean;
  status: "active" | "archived" | "deleted";
  created_at: string;
  updated_at: string;
  archived_at: string | null;
  deleted_at: string | null;
}

export interface NameCheck {
  valid: boolean;
  duplicate: boolean;
  message: string | null;
}

export interface NextAction {
  kind: string;
  label: string;
  reason: string;
  href: string;
}

export interface StageStatus {
  key: "sources" | "pipeline" | "dataset" | "evaluation" | "export";
  label: string;
  status: "done" | "todo" | "unavailable";
  detail: string;
}

export interface Overview {
  project: Project;
  next_action: NextAction;
  change_summary: string;
  stages: StageStatus[];
  source_count: number;
}

export interface GeneralSettings {
  ui_language: "ko" | "en";
  theme: "light" | "dark" | "system";
  term_order: "plain_first" | "term_first";
  default_project_language: ProjectLanguage;
  start_page: "continue" | "projects";
}

export interface BudgetSettings {
  app_limit: number;
  currency: "KRW";
  on_limit: "stop_save_partial";
  warn_ratio: number;
}

export interface SecuritySettings {
  external_transfer: "block" | "ask";
  log_scope: "codes_only" | "with_inputs";
  url_allowlist: string[];
  usage_stats: boolean;
  bind: string;
  bind_editable: boolean;
  mode: "local" | "vercel";
}

export interface Usage {
  month: string;
  total_cost_est: number;
  is_estimate: boolean;
  calls: number;
  unpriced_calls: number;
  app_limit: number;
  warn_ratio: number;
  by_project: { project_id: string; name: string; calls: number; cost_est: number; unpriced_calls: number }[];
}
