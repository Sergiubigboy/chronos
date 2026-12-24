import { useCallback, useEffect, useRef, useState } from "react";
import { act, api, ApiError } from "./lib/api";
import { useLive, useOffline } from "./lib/live";
import { go, PAGES, useRoute } from "./lib/nav";
import { toast, useToast } from "./lib/toast";
import { Icon } from "./components/Icon";
import { Talk } from "./components/Talk";
import { Login } from "./pages/Login";
import { Today } from "./pages/Today";
import { Money, Project } from "./pages/Money";
import { Journal } from "./pages/Journal";
import { You } from "./pages/You";
import { Settings } from "./pages/Settings";
import { House } from "./pages/House";
import { Lists } from "./pages/Lists";
import { Search } from "./pages/Search";
import { Recap } from "./pages/Recap";
import { Desk } from "./pages/Desk";

type Status = { authed: boolean; name: string; pin_len: number };
const WIDE = "(min-width: 1240px)"; // room for the conversation beside the page

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const check = useCallback(() => { setError(null); api.get<Status>("/api/auth/status").then(setStatus).catch(setError); }, []);
  useEffect(() => {
    check();
    const out = () => setStatus((s) => s && { ...s, authed: false });
    window.addEventListener("kairo:logout", out);
    return () => window.removeEventListener("kairo:logout", out);
  }, [check]);
  const kiosk = location.pathname === "/birou";
  useEffect(() => { // the kiosk starts together with the core: keep knocking until it answers
    if (!error || !kiosk) return;
    const h = setTimeout(check, 3000);
    return () => clearTimeout(h);
  }, [error, kiosk, check]);
  useEffect(() => { if (status && !kiosk) document.title = status.name; }, [status, kiosk]);

  if (error) return <main className="lock full"><h1>Kairo</h1><p>{error.message}</p><button className="btn" onClick={check}>Încearcă din nou</button></main>;
  if (!status) return <main className="lock full"><span className="typing" aria-label="Se încarcă"><i /><i /><i /></span></main>;
  if (!status.authed) return <Login name={status.name} length={status.pin_len || 4} onOk={() => setStatus({ ...status, authed: true })} />;
  return kiosk ? <Desk /> : <Shell name={status.name} />;
}

function Shell({ name }: { name: string }) {
  const { page, sub } = useRoute();
  const [wide, setWide] = useState(() => matchMedia(WIDE).matches);
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState<{ mode: "voice" | "text"; n: number }>({ mode: "text", n: 0 });
  const [t, closeToast] = useToast();
  const offline = useOffline();
  const press = useRef<number | null>(null);
  const talking = open || wide;

  const talk = useCallback((mode: "voice" | "text") => { setOpen(true); setStart((s) => ({ mode, n: s.n + 1 })); }, []);
  const close = useCallback(() => { setOpen(false); setStart((s) => ({ ...s, n: 0 })); }, []);
  useEffect(() => {
    if (new URLSearchParams(location.search).has("voce")) { history.replaceState({}, "", location.pathname + location.hash); talk("voice"); }
    const m = matchMedia(WIDE), w = () => setWide(m.matches);
    m.addEventListener("change", w);
    const key = (e: KeyboardEvent) => {
      if (document.querySelector("dialog[open]")) return;
      const el = e.target as HTMLElement;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); talk("text"); return; }
      if (e.code !== "Space" || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      // Space belongs to whatever the keyboard is on; it means "talk" only when it is on nothing
      if (el.closest("input, textarea, select, summary, [contenteditable]") || (el.closest("button, a, [role]") && el.matches(":focus-visible"))) return;
      e.preventDefault(); el.blur(); talk("voice");
    };
    const evt = (e: Event) => talk((e as CustomEvent).detail || "voice");
    window.addEventListener("keydown", key);
    window.addEventListener("kairo:talk", evt);
    return () => { m.removeEventListener("change", w); window.removeEventListener("keydown", key); window.removeEventListener("kairo:talk", evt); };
  }, [talk]);
  // what Kairo says on his own while the app is open and the conversation isn't on screen
  useLive((e) => { if (e.type === "notify" && !talking && e.data?.text) toast(e.data.text, { from: name }); });

  const toastEl = useRef<HTMLDivElement>(null);
  useEffect(() => { // above an open sheet too: the browser keeps those in a layer of their own
    const el = toastEl.current;
    if (t && el?.showPopover) { try { el.hidePopover(); } catch { /* not shown */ } el.showPopover(); }
  }, [t]);

  const body = page === "azi" ? (sub === "liste" ? <Lists /> : sub === "cauta" ? <Search /> : <Today />)
    : page === "bani" ? (sub ? <Project key={sub} slug={sub} /> : <Money />)
    : page === "jurnal" ? <Journal key={sub || ""} day={sub} />
    : sub === "setari" ? <Settings /> : sub === "casa" ? <House /> : sub === "cifre" ? <Recap /> : <You />;

  // tap = talk; hold = type
  const letGo = () => { if (press.current) { clearTimeout(press.current); press.current = null; return true; } return false; };
  const tab = (x: (typeof PAGES)[number]) => (
    <button key={x.id} className="tab" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}><Icon name={x.icon} />{x.label}</button>
  );

  return (
    <div className={`shell ${wide ? "with-talk" : ""}`}>
      <nav className="side" aria-label="Pagini">
        <p className="brand">{name}</p>
        {PAGES.map((x) => <button key={x.id} className="side-link" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}><Icon name={x.icon} />{x.label}</button>)}
        <div className="side-foot">
          <button className="btn primary wide" onClick={() => talk("voice")}><Icon name="mic" size={20} />Vorbește</button>
          <p className="hint"><kbd>spațiu</kbd> vorbește, <kbd>{/Mac|iP/.test(navigator.platform) ? "⌘" : "Ctrl"} K</kbd> scrie</p>
        </div>
      </nav>

      <main className="main" data-page={page}>
        {offline && <p className="offline" role="status">Nu am legătură cu Kairo. Vezi ce știam ultima dată, reîncerc singur.</p>}
        {body}
      </main>

      <nav className="tabbar" aria-label="Pagini">
        {PAGES.slice(0, 2).map(tab)}
        <button className="mic" aria-label="Vorbește cu Kairo. Ține apăsat ca să scrii."
          onPointerDown={() => { press.current = window.setTimeout(() => { press.current = null; talk("text"); }, 450); }}
          onPointerUp={() => { if (letGo()) talk("voice"); }} onPointerLeave={letGo} onPointerCancel={letGo}
          onClick={(e) => { if (e.detail === 0) talk("voice"); /* keyboard */ }} onContextMenu={(e) => e.preventDefault()}><Icon name="mic" size={28} /></button>
        {PAGES.slice(2).map(tab)}
      </nav>

      <Talk open={talking} docked={wide} start={start} onClose={close} />

      {t && (
        <div ref={toastEl} popover="manual" className={`toast ${t.bad ? "bad" : ""}`} role={t.bad ? "alert" : "status"} key={t.id}>
          <span className="grow">{t.from && <b>{t.from}: </b>}{t.text}</span>
          {t.undo && <button onClick={() => { closeToast(); act(t.undo!.tool, t.undo!.args); }}>Anulează</button>}
          {t.from && <button onClick={() => { closeToast(); talk("text"); }}>Răspunde</button>}
        </div>
      )}
    </div>
  );
}
