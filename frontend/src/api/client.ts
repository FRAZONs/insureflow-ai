/**
 * Minimal fetch wrapper for the InsureFlow gateway.
 * - All paths are relative (/api/...), same origin as the SPA.
 * - Parses the error envelope (skill.md §5.4) into ApiError.
 * - On a 401, tries one silent refresh (shared between concurrent calls), retries once,
 *   and otherwise notifies the auth layer so it can redirect to /login.
 */

export interface ErrorDetail {
  field?: string;
  issue?: string;
  [key: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetail[];
  readonly requestId?: string;

  constructor(status: number, code: string, message: string, details: ErrorDetail[] = [], requestId?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

const GENERIC_MESSAGES: Record<number, string> = {
  0: 'Could not reach the server. Check your connection and try again.',
  401: 'Your session has expired. Please sign in again.',
  403: 'You are not allowed to do that.',
  404: 'Not found.',
  429: 'Too many requests. Please wait a moment and try again.',
  502: 'The service is temporarily unavailable. Please try again shortly.',
  503: 'The service is temporarily unavailable. Please try again shortly.',
  504: 'The service took too long to respond. Please try again.',
};

/** Builds an ApiError from a non-2xx response, tolerating bodies that are not the standard envelope. */
export async function parseError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    const text = await res.text();
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  const requestId = res.headers.get('X-Request-ID') ?? undefined;
  const err = (body as { error?: Record<string, unknown> } | null)?.error;
  if (err && typeof err === 'object') {
    return new ApiError(
      res.status,
      typeof err.code === 'string' ? err.code : `HTTP_${res.status}`,
      typeof err.message === 'string' ? err.message : (GENERIC_MESSAGES[res.status] ?? 'Something went wrong.'),
      Array.isArray(err.details) ? (err.details as ErrorDetail[]) : [],
      typeof err.request_id === 'string' ? err.request_id : requestId,
    );
  }
  return new ApiError(
    res.status,
    `HTTP_${res.status}`,
    GENERIC_MESSAGES[res.status] ?? `Request failed (${res.status}).`,
    [],
    requestId,
  );
}

// ---- auth bridge (configured by AuthProvider) ---------------------------------------------

export interface AuthBridge {
  getToken: () => string | null;
  /** Attempts a silent refresh; resolves to the new access token or null. */
  refresh: () => Promise<string | null>;
  /** Called when the session cannot be restored after a 401. */
  onAuthFailure: () => void;
}

let bridge: AuthBridge = {
  getToken: () => null,
  refresh: async () => null,
  onAuthFailure: () => undefined,
};

export function configureAuth(next: AuthBridge): void {
  bridge = next;
}

let refreshInFlight: Promise<string | null> | null = null;

function refreshOnce(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = bridge
      .refresh()
      .catch(() => null)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

// ---- requests -----------------------------------------------------------------------------

export interface RequestOptions {
  method?: string;
  /** JSON-serialised unless it is FormData. */
  body?: unknown;
  headers?: Record<string, string>;
  /** Skip the refresh-on-401 logic (used by the auth endpoints themselves). */
  skipAuthRetry?: boolean;
  /** Lets the caller cancel the request (used by the streaming chat). */
  signal?: AbortSignal;
}

async function send(path: string, opts: RequestOptions, token: string | null): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers };
  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) {
    body = opts.body; // the browser sets the multipart boundary
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.body);
  }
  if (token) headers.Authorization = `Bearer ${token}`;
  try {
    return await fetch(path, { method: opts.method ?? 'GET', headers, body, credentials: 'include', signal: opts.signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e; // a deliberate cancel is not a network error
    throw new ApiError(0, 'NETWORK_ERROR', GENERIC_MESSAGES[0]);
  }
}

/** Performs a request and returns the raw (2xx) Response; throws ApiError otherwise. */
export async function apiRaw(path: string, opts: RequestOptions = {}): Promise<Response> {
  let res = await send(path, opts, bridge.getToken());
  if (res.status === 401 && !opts.skipAuthRetry) {
    const token = await refreshOnce();
    if (token) res = await send(path, opts, token);
    if (res.status === 401) bridge.onAuthFailure();
  }
  if (!res.ok) throw await parseError(res);
  return res;
}

/** Performs a JSON request. Resolves to undefined for 204 / empty bodies. */
export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiRaw(path, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** Builds a query string, skipping empty values. */
export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') search.set(k, String(v));
  }
  const s = search.toString();
  return s ? `?${s}` : '';
}

/** Fetches an authenticated file (documents need the bearer token) and opens it in a new tab. */
export async function openAuthenticatedFile(path: string): Promise<void> {
  const res = await apiRaw(path, { headers: { Accept: '*/*' } });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  window.open(url, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}
