// Demo build only (VITE_DEMO=1): no server. GETs come from demo-data.json, a snapshot of invented data
// (scripts/build_demo.sh),
// writes answer politely and change nothing. The clock is moved to the snapshot's morning.
let SNAP: Record<string, unknown> = {};
const DEMO_NOW = new Date(2026, 11, 17, 10, 5).getTime();

function shiftClock() {
  const offset = DEMO_NOW - Date.now();
  const Real = Date;
  class DemoDate extends Real {
    constructor(...a: unknown[]) {
      if (a.length === 0) super(Real.now() + offset);
      else super(...(a as [number]));
    }
    static now() { return Real.now() + offset; }
  }
  (window as unknown as { Date: DateConstructor }).Date = DemoDate as unknown as DateConstructor;
}

const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const NOTE = "Asta e un demo: nimic nu se salvează. Pe Pi, aici se face treaba pe bune.";

function answer(method: string, path: string, body: string | undefined) {
  if (method === "GET") {
    if (path in SNAP) return json(SNAP[path]);
    const bare = path.split("?")[0];
    const near = Object.keys(SNAP).find((k) => k.split("?")[0] === bare);
    if (near) return json(SNAP[near]);
    if (bare.startsWith("/api/journal/search")) return json({ results: [] });
    if (bare.startsWith("/api/journal/day/")) return json({ day: bare.split("/").pop(), entries: [], photos: [] });
    return json({ ok: false, message: "Nu e în demo." }, 404);
  }
  if (path === "/api/chat") {
    let text = "";
    try { text = JSON.parse(body || "{}").text || ""; } catch { /* empty */ }
    return json({ ok: true, text: `Am înțeles: „${text}”. ${NOTE}`, via: "demo" });
  }
  if (path.startsWith("/api/auth/") || path.startsWith("/api/journal/")) return json({ ok: true, message: "ok" });
  return json({ ok: true, message: NOTE });
}

export async function installDemo() {
  const realFetch = window.fetch.bind(window);
  const inline = document.getElementById("demo-data");
  SNAP = inline ? JSON.parse(inline.textContent || "{}") : await (await realFetch("./demo-data.json")).json();
  shiftClock();
  const tag = document.createElement("div");
  tag.textContent = "demo · date inventate";
  tag.style.cssText = "position:fixed;top:6px;right:50%;transform:translateX(50%);z-index:99;font:500 11px var(--mono,monospace);"
    + "padding:3px 8px;border-radius:99px;background:var(--signal,#22c55e);color:var(--signal-ink,#111);pointer-events:none;opacity:.9";
  document.body.appendChild(tag);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const u = new URL(url, location.href);
    if (!u.pathname.includes("/api/")) return realFetch(input, init);
    const path = u.pathname.slice(u.pathname.indexOf("/api/")) + u.search;
    return answer((init?.method || "GET").toUpperCase(), decodeURIComponent(path), typeof init?.body === "string" ? init.body : undefined);
  };
}
