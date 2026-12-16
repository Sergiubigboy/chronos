export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const r = await fetch(url, init);
  if (r.status === 401) window.dispatchEvent(new Event("kairo:logout"));
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || j.message || msg; } catch { /* empty */ }
    throw new ApiError(r.status, msg);
  }
  return r.json();
}

export const api = {
  get: <T,>(url: string) => req<T>("GET", url),
  post: <T,>(url: string, body?: unknown) => req<T>("POST", url, body ?? {}),
  tool: <T = ToolResult>(name: string, args: Record<string, unknown> = {}) => req<T>("POST", `/api/tools/${name}`, args),
};

export type ToolResult = { ok: boolean; message: string; [k: string]: unknown };
