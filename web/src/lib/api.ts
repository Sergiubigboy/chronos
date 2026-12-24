import { toast } from "./toast";

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export const OFFLINE = "Nu ajung la Kairo. Verifică dacă ești pe aceeași rețea.";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  let r: Response;
  try { r = await fetch(url, init); } catch { throw new ApiError(0, OFFLINE); }
  if (r.status === 401 && !url.startsWith("/api/auth/login") && !url.startsWith("/api/journal/unlock")) window.dispatchEvent(new Event("kairo:logout"));
  if (!r.ok) {
    let msg = `Ceva n-a mers (${r.status}).`;
    try { const j = await r.json(); msg = (typeof j.detail === "string" && j.detail) || j.message || msg; } catch { /* not JSON */ }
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
export type Undo = { tool: string; args?: Record<string, unknown> };

/** Run a tool from a button: its answer or its error always ends up in the toast, never in silence. */
export async function act(name: string, args: Record<string, unknown> = {}, undo?: Undo): Promise<ToolResult> {
  let r: ToolResult;
  try { r = await api.tool(name, args); } catch (e) { r = { ok: false, message: (e as Error).message }; }
  toast(r.message.replace(/ ?Scrie „anulează” dacă am greșit\./, ""), { undo: r.ok ? undo : undefined, bad: !r.ok });
  return r;
}
export const MONEY_UNDO: Undo = { tool: "finance_undo_last" };
