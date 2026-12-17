import { useEffect, useRef, useState, useCallback } from "react";
import { api } from "./api";

type Evt = { type: string; data: any };
const listeners = new Set<(e: Evt) => void>();
let ws: WebSocket | null = null;

function connect() {
  if (import.meta.env.VITE_DEMO) return;
  if (ws && ws.readyState <= 1) return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/api/ws`);
  ws.onmessage = (m) => { try { const e = JSON.parse(m.data); listeners.forEach((l) => l(e)); } catch { /* ignore */ } };
  ws.onclose = () => setTimeout(connect, 3000);
}

export function useLive(fn: (e: Evt) => void) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    connect();
    const l = (e: Evt) => ref.current(e);
    listeners.add(l);
    return () => { listeners.delete(l); };
  }, []);
}

/** Fetch JSON and refetch on any relevant live event. */
export function useData<T>(url: string | null, refreshOn: string[] = ["tool", "commitment", "chat"]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    if (!url) return;
    api.get<T>(url).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message));
  }, [url]);
  useEffect(load, [load]);
  useLive((e) => { if (refreshOn.includes(e.type)) load(); });
  return { data, error, reload: load, setData };
}
