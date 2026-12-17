import { useEffect, useState } from "react";
import { go, PAGES } from "../lib/nav";
import { api } from "../lib/api";
import { Icon } from "../components/Icon";
import { Empty, Label } from "../components/ui";

type Proj = { slug: string; name: string; status: string; runs?: number; last_summary?: string; running?: boolean };
const STATUS: Record<string, string> = { working: "lucrez", queued: "pornește", ready: "gata", error: "eroare" };

function Projects() {
  const [list, setList] = useState<Proj[] | null>(null);
  useEffect(() => { api.tool<{ projects: Proj[] }>("project_list").then((r) => setList(r.projects || [])).catch(() => setList([])); }, []);
  return (
    <>
      <Label idx="01">Proiecte pe Pi</Label>
      {list && list.length === 0 && <Empty>Spune-i pe Telegram „fă-mi un proiect nou: …” și Claude Code îl construiește pe Pi cât ești plecat.</Empty>}
      <div className="rows">
        {(list || []).map((p) => (
          <div key={p.slug} className="row" style={{ alignItems: "flex-start" }}>
            <div className="grow">
              <div style={{ fontWeight: 500 }}>{p.name}</div>
              {p.last_summary && <div className="faint" style={{ fontSize: 13, marginTop: 2 }}>{p.last_summary.slice(0, 160)}</div>}
            </div>
            <span className="pill">{p.running ? "lucrez" : STATUS[p.status] || p.status}{p.runs ? ` · ${p.runs}` : ""}</span>
          </div>
        ))}
      </div>
    </>
  );
}

export function More() {
  return (
    <>
      <div className="topbar"><h1>Tot</h1></div>
      <div className="rows">
        {PAGES.map((p, i) => (
          <button key={p.id} className="row button" onClick={() => go(p.id)}>
            <span className="meta faint">{String(i + 1).padStart(2, "0")}</span><Icon name={p.icon} /><div className="grow">{p.label}</div><span className="faint">›</span>
          </button>
        ))}
        <a className="row button" href="/voce" style={{ textDecoration: "none", color: "inherit" }}>
          <span className="meta faint">{String(PAGES.length + 1).padStart(2, "0")}</span><Icon name="chat" /><div className="grow">Voce</div><span className="faint">›</span>
        </a>
      </div>
      <Projects />
    </>
  );
}
