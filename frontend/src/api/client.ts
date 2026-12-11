// Every call to the API goes through here: same origin (the session cookie goes with it, the page
// never sees it), JSON in and out, the anti-forgery header on every change, and errors as codes.
import { API_PREFIX, CSRF_HEADER, CSRF_VALUE } from "../config";

export type Params = Record<string, string | number | undefined>;

/** An API answer other than 2xx: `code` is the API's error code ("network" when there was none). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | undefined;

  constructor(status: number, code: string, requestId?: string) {
    super(code);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

/** Called when the session is gone (401) or a temporary password must be changed first (403). */
type SessionListener = (error: ApiError) => void;
let sessionListener: SessionListener | null = null;

export function onSessionProblem(listener: SessionListener | null): void {
  sessionListener = listener;
}

const SESSION_CODES = new Set(["not_logged_in", "session_expired", "password_change_required"]);

function url(path: string, params?: Params): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined) query.set(key, String(value));
  }
  const text = query.toString();
  return API_PREFIX + path + (text ? `?${text}` : "");
}

async function send<T>(method: string, path: string, options: {
  params?: Params; body?: unknown; signal?: AbortSignal; quiet?: boolean;
}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") headers[CSRF_HEADER] = CSRF_VALUE;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(url(path, options.params), {
      method,
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(0, "network");
  }
  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (response.ok) return payload as T;
  const answer = (payload ?? {}) as { error?: unknown; request_id?: unknown };
  const error = new ApiError(response.status, typeof answer.error === "string" ? answer.error : "error",
    typeof answer.request_id === "string" ? answer.request_id : undefined);
  if (!options.quiet && SESSION_CODES.has(error.code)) sessionListener?.(error);
  throw error;
}

export function apiGet<T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> {
  return send<T>("GET", path, { params, signal });
}

/** A change (login, logout, password). quiet: a 401 here is an answer, not a lost session. */
export function apiPost<T>(path: string, body?: unknown, quiet = false): Promise<T> {
  return send<T>("POST", path, { body, quiet });
}

/** "Who am I" at start-up: a 401 only means "not logged in yet". */
export function apiMe<T>(): Promise<T> {
  return send<T>("GET", "/auth/me", { quiet: true });
}
