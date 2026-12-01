/**
 * InternConnect API client.
 *
 * - Access token: kept in memory only (never localStorage), sent as `Authorization: Bearer`.
 * - Refresh token: httpOnly cookie set by Django on /api/v1/auth/; renewed via POST /auth/refresh/.
 * - Every request sends `X-Requested-With: XMLHttpRequest` (the backend's CSRF defence for
 *   cookie-authenticated endpoints) and `credentials: "include"` so the cookie flows.
 * - A 401 triggers one silent refresh (single-flight) and a retry.
 */

const ORIGIN = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
export const API_BASE = `${ORIGIN}/api/v1`;

let accessToken: string | null = null;
let refreshPromise: Promise<boolean> | null = null;
let onAuthLost: (() => void) | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}
export function setAuthLostHandler(fn: () => void) {
  onAuthLost = fn;
}

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, data: any) {
    super(extractMessage(data) || `Request failed (${status})`);
    this.status = status;
    this.data = data;
  }
  /** Field -> first error message, for form display. */
  get fields(): Record<string, string> {
    const out: Record<string, string> = {};
    // A coded error ({detail, code, ...extra}) is one message plus data, never per-field errors.
    if (this.data && typeof this.data === "object" && !Array.isArray(this.data) && typeof this.data.code !== "string") {
      for (const [k, v] of Object.entries(this.data)) {
        if (k === "detail" || k === "code") continue;
        out[k] = Array.isArray(v) ? String(v[0]) : typeof v === "object" ? JSON.stringify(v) : String(v);
      }
    }
    return out;
  }
}

function extractMessage(data: any): string {
  if (!data) return "";
  if (typeof data === "string") return data.slice(0, 300);
  if (Array.isArray(data)) return String(data[0] ?? "");
  if (data.detail) return Array.isArray(data.detail) ? String(data.detail[0]) : String(data.detail);
  if (data.non_field_errors) return String(data.non_field_errors[0]);
  const first = Object.values(data)[0] as any;
  return Array.isArray(first) ? String(first[0]) : typeof first === "string" ? first : "Please check the form.";
}

type Options = {
  method?: string;
  body?: any; // object -> JSON, FormData -> multipart
  params?: Record<string, any>;
  raw?: boolean; // return the Response (downloads)
  auth?: boolean; // attempt refresh on 401 (default true)
};

export function buildQuery(params?: Record<string, any>): string {
  if (!params) return "";
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)));
    else q.append(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

async function rawFetch(path: string, opts: Options): Promise<Response> {
  const headers: Record<string, string> = { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) body = opts.body;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  return fetch(`${API_BASE}${path}${buildQuery(opts.params)}`, {
    method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
    headers,
    body,
    credentials: "include",
  });
}

/** POST /auth/refresh/ once, shared by concurrent callers. */
export function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = fetch(`${API_BASE}/auth/refresh/`, {
      method: "POST",
      headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
      credentials: "include",
    })
      .then(async (r) => {
        if (!r.ok || !isJson(r)) {
          setAccessToken(null);
          return false;
        }
        const data = await r.json();
        setAccessToken(data.access);
        lastSessionUser = data.user;
        return true;
      })
      .catch(() => false)
      .finally(() => {
        setTimeout(() => (refreshPromise = null), 0);
      });
  }
  return refreshPromise;
}
export let lastSessionUser: any = null;

const UNREACHABLE = { detail: "We couldn't reach the InternConnect server. Please try again in a moment." };

/** The API always answers JSON; anything else (an HTML error page from a proxy or a host that
 *  isn't up yet) means the backend is unreachable. */
function isJson(res: Response) {
  return (res.headers.get("Content-Type") || "").includes("application/json");
}

export async function api<T = any>(path: string, opts: Options = {}): Promise<T> {
  let res: Response;
  try {
    res = await rawFetch(path, opts);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (res.status === 401 && opts.auth !== false && !path.startsWith("/auth/")) {
    const ok = await refreshSession();
    if (ok) res = await rawFetch(path, opts);
    else if (accessToken === null && onAuthLost) onAuthLost();
  }
  if (opts.raw) {
    if (!res.ok) throw new ApiError(res.status, await safeJson(res));
    return res as unknown as T;
  }
  if (res.status === 204) return undefined as T;
  if (!isJson(res)) throw new ApiError(res.status >= 400 ? res.status : 502, UNREACHABLE);
  const data = await safeJson(res);
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

async function safeJson(res: Response) {
  const text = await res.text();
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return text;
  }
}

/** Download a protected file (resume, CSV, .ics) using the bearer token. */
export async function downloadFile(path: string, fallbackName: string, params?: Record<string, any>, inline = false) {
  const res = await api<Response>(path, { raw: true, params });
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const name = match ? decodeURIComponent(match[1]) : fallbackName;
  const url = URL.createObjectURL(blob);
  if (inline) {
    window.open(url, "_blank", "noopener");
  } else {
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Public media: S3 gives absolute signed URLs; local storage gives /media/... paths. */
export function mediaUrl(path?: string | null): string | undefined {
  if (!path) return undefined;
  return /^https?:\/\//.test(path) ? path : `${ORIGIN}${path}`;
}
