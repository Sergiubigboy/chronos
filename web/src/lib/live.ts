import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

type Evt = { type: string; data: any };
const DEMO = !!import.meta.env.VITE_DEMO;
const listeners = new Set<(e: Evt) => void>();
let ws: WebSocket | null = null;
let retry = 0;
let timer: number | undefined;
let wasOpen = false;
let version: string | null = null;

const emit = (type: string, data: any = {}) => listeners.forEach((l) => l({ type, data }));

function connect() {
  if (DEMO || (ws && ws.readyState <= WebSocket.OPEN)) return;
  clearTimeout(timer);
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const sock = new WebSocket(`${proto}://${location.host}/api/ws?client=web`);
  ws = sock;
  sock.onopen = () => {
    retry = 0;
    emit("online");
    if (wasOpen) emit("resync"); // what happened while the line was down is not replayed: fetch again
    wasOpen = true;
  };
  sock.onmessage = (m) => {
    let e: Evt;
    try { e = JSON.parse(m.data); } catch { return; }
    if (e.type === "hello") {
      // the Pi updated itself: load the matching page, but never under his fingers
      if (version && e.data.version !== version && document.hidden) location.reload();
      version = version || e.data.version;
    }
    listeners.forEach((l) => l(e));
  };
  sock.onclose = () => {
    if (ws !== sock) return;
    ws = null;
    emit("offline");
    timer = window.setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++));
  };
}

// A phone freezes the page in the background: the socket can be dead without saying so.
let hiddenAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  if (DEMO || !hiddenAt || Date.now() - hiddenAt < 5000) return;
  if (listeners.size) {
    const old = ws; ws = null; retry = 0; old?.close();
    connect();
  }
});
window.addEventListener("online", () => { retry = 0; if (listeners.size) connect(); });

export function useLive(fn: (e: Evt) => void) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    const l = (e: Evt) => ref.current(e);
    listeners.add(l);
    connect();
    return () => { listeners.delete(l); };
  }, []);
}

/** True after the line to the Pi has been down for a few seconds. */
export function useOffline() {
  const [off, setOff] = useState(false);
  const h = useRef<number | undefined>(undefined);
  useLive((e) => {
    if (e.type === "online") { clearTimeout(h.current); h.current = undefined; setOff(false); }
    if (e.type === "offline" && h.current === undefined) h.current = window.setTimeout(() => setOff(true), 4000);
  });
  useEffect(() => () => clearTimeout(h.current), []);
  return off;
}

const cache = new Map<string, unknown>();
export const forget = (prefix: string) => [...cache.keys()].filter((k) => k.startsWith(prefix)).forEach((k) => cache.delete(k));

/** Fetch JSON, show the last known answer meanwhile, and fetch again after any relevant live event. */
export function useData<T>(url: string | null, refreshOn: string[] = ["tool", "plan", "chat"]) {
  const [state, setState] = useState<{ url: string | null; data: T | null }>({ url, data: url ? (cache.get(url) as T) ?? null : null });
  const [error, setError] = useState<ApiError | null>(null);
  const seq = useRef(0);
  const soon = useRef<number | undefined>(undefined);
  const load = useCallback(async () => {
    if (!url) return;
    const mine = ++seq.current;
    try {
      const d = await api.get<T>(url);
      if (mine !== seq.current) return; // a newer request is on its way
      cache.set(url, d);
      setState({ url, data: d }); setError(null);
    } catch (e) { if (mine === seq.current) setError(e as ApiError); }
  }, [url]);
  useEffect(() => { load(); return () => { seq.current++; clearTimeout(soon.current); }; }, [load]);
  useLive((e) => {
    if (e.type !== "resync" && !refreshOn.includes(e.type)) return;
    clearTimeout(soon.current); // one action fires several events: one fetch is enough
    soon.current = window.setTimeout(load, 120);
  });
  const data = state.url === url ? state.data : url ? (cache.get(url) as T) ?? null : null;
  return { data, error, reload: load };
}
