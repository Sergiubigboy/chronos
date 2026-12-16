import { useEffect, useState } from "react";
import { api } from "./lib/api";
import { go, PAGES, usePage } from "./lib/nav";
import { toast, useToast } from "./lib/toast";
import { Icon } from "./components/Icon";
import { QuickAdd } from "./components/QuickAdd";
import { Login } from "./pages/Login";
import { Today } from "./pages/Today";
import { Money } from "./pages/Money";
import { Journal } from "./pages/Journal";
import { Chat } from "./pages/Chat";
import { Commitments } from "./pages/Commitments";
import { Routines } from "./pages/Routines";
import { House } from "./pages/House";
import { Body } from "./pages/Body";
import { Settings } from "./pages/Settings";
import { More } from "./pages/More";

export function App() {
  const [auth, setAuth] = useState<null | boolean>(null);
  const [name, setName] = useState("Kairo");
  const [add, setAdd] = useState<null | "expense" | "journal" | "commitment" | "menu">(null);
  const page = usePage();
  const [t, closeToast] = useToast();

  useEffect(() => {
    api.get<{ authed: boolean; name: string }>("/api/auth/status").then((s) => { setAuth(s.authed); setName(s.name); }).catch(() => setAuth(false));
    const out = () => setAuth(false);
    window.addEventListener("kairo:logout", out);
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setAdd("menu"); }
    };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("kairo:logout", out); window.removeEventListener("keydown", key); };
  }, []);
  useEffect(() => { document.title = name; }, [name]);

  if (auth === null) return null;
  if (!auth) return <Login name={name} onOk={() => setAuth(true)} />;

  const body = {
    azi: <Today onAdd={setAdd} />, bani: <Money onAdd={() => setAdd("expense")} />, jurnal: <Journal />, chat: <Chat />,
    angajamente: <Commitments onAdd={() => setAdd("commitment")} />, rutine: <Routines />, casa: <House />, corp: <Body />,
    setari: <Settings />, mai: <More />,
  }[page];

  const tabs: { id: typeof page; label: string; icon: string }[] = [
    { id: "azi", label: "Azi", icon: "today" }, { id: "bani", label: "Bani", icon: "money" },
    { id: "jurnal", label: "Jurnal", icon: "journal" }, { id: "chat", label: "Chat", icon: "chat" },
  ];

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
          <button className="btn primary" onClick={() => setAdd("menu")}><Icon name="plus" size={18} />Adaugă <span className="kbd" style={{ color: "inherit", borderColor: "currentColor", opacity: .6 }}>⌘K</span></button>
        </div>
      </nav>

      <main className="main">{body}</main>

      <nav className="tabbar" aria-label="Navigație">
        {tabs.slice(0, 2).map((x) => (
          <button key={x.id} className="tab" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}>
            <Icon name={x.icon} />{x.label}
          </button>
        ))}
        <button className="tab-add" aria-label="Adaugă" onClick={() => setAdd("menu")}><Icon name="plus" size={26} /></button>
        {tabs.slice(2).map((x) => (
          <button key={x.id} className="tab" aria-current={page === x.id ? "page" : undefined} onClick={() => go(x.id)}>
            <Icon name={x.icon} />{x.label}
          </button>
        ))}
      </nav>

      <QuickAdd mode={add} onMode={setAdd} />

      {t && (
        <div className="toast" role="status">
          <span style={{ flex: 1 }}>{t.text}</span>
          {t.undo && <button onClick={async () => { closeToast(); const r = await api.tool("finance_undo_last"); toast(r.message); }}>Anulează</button>}
        </div>
      )}
    </div>
  );
}
