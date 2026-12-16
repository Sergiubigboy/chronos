import { useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { hm, shortDate, STATE_RO, todayIso } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { Empty, Label, Sheet } from "../components/ui";

type C = { id: number; title: string; due_at: string; window_end?: string; state: string; importance: number; recurrence?: string; proof: string; postponed_count: number };
type R = { commitments: C[]; tokens_left: number; emergency_left: number; stats: { done: number; missed: number; postponed: number; rate: number; closed: number; emergency: number }; patterns: string[]; tone: string; away: any };
const TONE: Record<string, string> = { gentle: "blând", normal: "normal", firm: "ferm" };

export function Commitments({ onAdd }: { onAdd: () => void }) {
  const [scope, setScope] = useState("today");
  const { data, reload } = useData<R>(`/api/commitments?scope=${scope}`);
  const [sel, setSel] = useState<C | null>(null);
  const [awayOpen, setAwayOpen] = useState(false);

  async function act(name: string, args: Record<string, unknown>) {
    const r = await api.tool(name, args);
    toast(r.message); setSel(null); reload();
  }

  return (
    <>
      <div className="topbar"><h1>Angajamente</h1>
        <div className="actions"><button className="btn small" onClick={onAdd}><Icon name="plus" size={16} />Nou</button></div>
      </div>

      {data && (
        <div className="grid-2">
          <div className="stat"><div className="k">Săptămâna</div><div className="v">{data.stats.rate}%</div>
            <div className="d">{data.stats.done} făcute · {data.stats.missed} ratate</div></div>
          <div className="stat"><div className="k">Azi</div><div className="v">{data.tokens_left}</div>
            <div className="d">amânări rămase · ton {TONE[data.tone]}</div></div>
        </div>
      )}

      <div className="seg mt">
        {[["today", "Azi"], ["week", "7 zile"], ["open", "Deschise"], ["history", "Istoric"]].map(([k, l]) =>
          <button key={k} aria-pressed={scope === k} onClick={() => setScope(k)}>{l}</button>)}
      </div>

      <section className="section">
        <Label idx="01">{scope === "history" ? "Închise" : "Lista"}</Label>
        <div className="rows">
          {data?.commitments.map((c) => (
            <button key={c.id} className={`row button ${c.state === "active" ? "now" : ""}`} onClick={() => setSel(c)}>
              <span className={`check ${c.state === "done" ? "on" : ""} ${c.state === "active" ? "active" : ""}`} aria-hidden>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round"><path d="M5 12.5l4 4L19 7" /></svg>
              </span>
              <div className="grow">
                <div className="t" style={c.state === "done" ? { color: "var(--muted)", textDecoration: "line-through", textDecorationColor: "var(--line-2)" } : undefined}>{c.title}</div>
                <div className="sub">{c.due_at.slice(0, 10) !== todayIso() ? shortDate(c.due_at) + " · " : ""}{hm(c.due_at)}{c.window_end ? `–${hm(c.window_end)}` : ""}
                  {c.recurrence ? " · se repetă" : ""}{c.postponed_count ? ` · amânat ${c.postponed_count}×` : ""}{c.importance === 3 ? " · important" : ""}</div>
              </div>
              {c.state !== "planned" && <span className={`state ${c.state}`}>{STATE_RO[c.state]}</span>}
            </button>
          ))}
          {data && !data.commitments.length && <Empty>Nimic aici. Seara te întreb ce faci mâine.</Empty>}
        </div>
      </section>

      {data && data.patterns.length > 0 && (
        <section className="section">
          <Label idx="02">Tipare</Label>
          {data.patterns.map((p) => <p key={p} className="otd" style={{ margin: "8px 0" }}>{p}</p>)}
        </section>
      )}

      <section className="section">
        <Label idx="03">Plecat</Label>
        {data?.away ? (
          <div className="row"><div className="grow">Mod plecat până pe <span className="mono">{data.away.end_day}</span></div>
            <button className="btn small" onClick={() => act("commitments_away_end", {})}>M-am întors</button></div>
        ) : (
          <div className="row"><div className="grow muted">Pleci câteva zile? Nu contează ca eșec.</div>
            <button className="btn small" onClick={() => setAwayOpen(true)}>Setează</button></div>
        )}
      </section>

      <Sheet open={!!sel} onClose={() => setSel(null)} title={sel ? sel.title : ""}>
        {sel && (
          <div className="stack">
            <p className="muted" style={{ margin: 0 }}>{STATE_RO[sel.state]} · {hm(sel.due_at)} · dovadă: {{ none: "fără", reply: "răspuns", photo: "poză", nfc: "tag NFC" }[sel.proof]}</p>
            {["planned", "active", "postponed"].includes(sel.state) && (
              <>
                <button className="btn primary" onClick={() => act("commitments_done", { id: sel.id })}>Făcut</button>
                <div className="chips">
                  {["+15m", "+30m", "+1h", "+2h"].map((w) => (
                    <button key={w} className="chip" disabled={!data?.tokens_left} onClick={() => act("commitments_postpone", { id: sel.id, until: w })}>Amână {w.slice(1)}</button>
                  ))}
                </div>
                <p className="faint" style={{ fontSize: 12.5, margin: 0 }}>{data?.tokens_left} amânări rămase azi · {data?.emergency_left} ieșiri de urgență luna asta</p>
                <button className="btn ghost" onClick={() => act("commitments_cancel", { id: sel.id, reason: "din aplicație" })}>Renunță</button>
                <button className="btn ghost bad" onClick={() => act("commitments_cancel", { id: sel.id, reason: "urgență", emergency: true })}>Urgență (apare în raport)</button>
              </>
            )}
          </div>
        )}
      </Sheet>

      <AwaySheet open={awayOpen} onClose={() => setAwayOpen(false)} onSave={(s, e) => { setAwayOpen(false); act("commitments_away", { start: s, end: e }); }} />
    </>
  );
}

function AwaySheet({ open, onClose, onSave }: { open: boolean; onClose: () => void; onSave: (s: string, e: string) => void }) {
  const [s, setS] = useState(todayIso());
  const [e, setE] = useState(todayIso());
  return (
    <Sheet open={open} onClose={onClose} title="Mod plecat">
      <label className="field"><span>De la</span><input className="input" type="date" value={s} onChange={(x) => setS(x.target.value)} /></label>
      <label className="field"><span>Până la</span><input className="input" type="date" value={e} onChange={(x) => setE(x.target.value)} /></label>
      <button className="btn primary" style={{ width: "100%" }} onClick={() => onSave(s, e)}>Pornește</button>
    </Sheet>
  );
}
