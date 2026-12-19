import { useEffect, useRef, useState } from "react";
import { api } from "./lib/api";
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
import { Desk } from "./pages/Desk";

export function App() {
  const [auth, setAuth] = useState<null | boolean>(null);
  const [name, setName] = useState("Kairo");
  const [talk, setTalk] = useState<null | "voice" | "text">(new URLSearchParams(location.search).has("voce") ? "voice" : null);
  const route = useRoute();
  const [t, closeToast] = useToast();
  const press = useRef<number | null>(null);

  useEffect(() => {
    api.get<{ authed: boolean; name: string }>("/api/auth/status").then((s) => { setAuth(s.authed); setName(s.name); }).catch(() => setAuth(false));
    const out = () => setAuth(false);
    window.addEventListener("kairo:logout", out);
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select, [contenteditable]");
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setTalk("text"); }
      else if (e.code === "Space" && !typing && !e.repeat) { e.preventDefault(); setTalk((x) => x ?? "voice"); }
    };
    window.addEventListener("keydown", key);
    const talkEvt = (e: Event) => setTalk((e as CustomEvent).detail || "voice");
    window.addEventListener("kairo:talk", talkEvt);
    return () => { window.removeEventListener("kairo:logout", out); window.removeEventListener("keydown", key); window.removeEventListener("kairo:talk", talkEvt); };
  }, []);
  useEffect(() => { document.title = name; }, [name]);
  useEffect(() => { if (talk && location.search) history.replaceState({}, "", location.pathname + location.hash); }, [talk]);

  if (auth === null) return null;
  if (!auth) return <Login name={name} onOk={() => setAuth(true)} />;
  if (location.pathname === "/birou") return <Desk />;   // the desk's big screen (kiosk)

  const { page, sub } = route;
  const body = page === "azi" ? <Today />
    : page === "bani" ? (sub ? <Project slug={sub} /> : <Money />)
    : page === "jurnal" ? <Journal />
    : sub === "setari" ? <Settings /> : sub === "casa" ? <House /> : <You />;

  // tap = talk; hold = type
  const down = () => { press.current = window.setTimeout(() => { press.current = null; setTalk("text"); }, 450); };
  const up = () => { if (press.current) { clearTimeout(press.current); press.current = null; setTalk("voice"); } };

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Navigație">
        <div className="brand"><span className="dot" />{name}</div>
        {PAGES.map((p, i) => (
          <button key={p.id} className="side-link" aria-current={page === p.id ? "page" : undefined} onClick={() => go(p.id)}>
            <span className="idx">{String(i + 1).padStart(2, "0")}</span>{p.label}
          </button>
        ))}
        <div className="side-foot">
          <button className="btn primary" onClick={() => setTalk("voice")}><Icon name="mic" size={18} />Vorbește <span className="kbd" style={{ color: "inherit", borderColor: "currentColor", opacity: .6 }}>space</span></button>
          <button className="btn ghost small" onClick={() => setTalk("text")}><Icon name="keyboard" size={16} />Scrie <span className="kbd">⌘K</span></button>
        </div>
      </nav>

      <main className="main">{body}</main>

      <nav className="tabbar" aria-label="Navigație">
        {PAGES.slice(0, 2).map((x) => (
          <button key={x.id} className="tab" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}>
            <Icon name={x.icon} />{x.label}
          </button>
        ))}
        <button className="tab-talk" aria-label="Vorbește cu Kairo (ține apăsat ca să scrii)"
          onPointerDown={down} onPointerUp={up} onPointerLeave={() => { if (press.current) { clearTimeout(press.current); press.current = null; } }}
          onContextMenu={(e) => e.preventDefault()}>
          <Icon name="mic" size={26} />
        </button>
        {PAGES.slice(2).map((x) => (
          <button key={x.id} className="tab" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}>
            <Icon name={x.icon} />{x.label}
          </button>
        ))}
      </nav>

      <Talk open={!!talk} start={talk || "voice"} onClose={() => setTalk(null)} />

      {t && (
        <div className="toast" role="status">
          <span style={{ flex: 1 }}>{t.text}</span>
          {t.undo && <button onClick={async () => { closeToast(); const r = await api.tool("finance_undo_last"); toast(r.message); }}>Anulează</button>}
        </div>
      )}
    </div>
  );
}
