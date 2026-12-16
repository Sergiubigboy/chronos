import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { hm, longDate, STATE_RO } from "../lib/fmt";
import { toast } from "../lib/toast";
import { DayRail } from "../components/DayRail";
import { Icon } from "../components/Icon";
import { Label, Money } from "../components/ui";

type C = { id: number; title: string; due_at: string; state: string; window_end?: string; importance: number };
type T = {
  name: string; next: C | null; commitments: C[]; tokens_left: number;
  money: { today_out: number; today_in: number; month_out: number; month_in: number; total: number; goal: { pct: number; have_eur_minor: number } };
  food: { kcal_mid: number; target: number; pct: number; meals: number };
  bus: null | { dest?: string; message?: string; error?: string };
  last_message: null | { ts: string; text: string };
  away: null | { end_day: string };
};

function Clock() {
  const [d, setD] = useState(new Date());
  useEffect(() => { const h = setInterval(() => setD(new Date()), 1000); return () => clearInterval(h); }, []);
  return (
    <>
      <div className="clock">{String(d.getHours()).padStart(2, "0")}:{String(d.getMinutes()).padStart(2, "0")}
        <span className="sec">{String(d.getSeconds()).padStart(2, "0")}</span></div>
      <div className="datebar"><span>{longDate(d)}</span></div>
    </>
  );
}

export function Today({ onAdd }: { onAdd: (m: "expense" | "journal" | "commitment") => void }) {
  const { data } = useData<T>("/api/today", ["tool", "commitment", "chat", "notify"]);
  const [tl, setTl] = useState<{ items: { kind: string; start: string; name: string; state?: string }[] } | null>(null);
  useEffect(() => { api.get<any>("/api/timeline").then(setTl).catch(() => {}); }, [data]);

  const marks = (tl?.items || []).map((i) => ({ at: i.start, kind: i.kind as any, state: i.state, title: i.name }));
  const open = (data?.commitments || []).filter((c) => ["planned", "active", "postponed"].includes(c.state));
  const n = data?.next;

  async function done(id: number) {
    const r = await api.tool("commitments_done", { id });
    toast(r.message);
  }

  return (
    <>
      <div className="topbar">
        <h1>{data?.name || "Kairo"}</h1>
        <div className="actions">
          <button className="btn icon ghost" aria-label="Mai mult" onClick={() => go("mai")}><Icon name="more" /></button>
        </div>
      </div>

      <section className="section">
        <Clock />
        <DayRail marks={marks} />
      </section>

      {data?.away && <p className="otd">Mod plecat până pe {data.away.end_day}. Nu te bat la cap.</p>}

      <section className="section">
        <Label idx="01" right={data ? `${data.tokens_left} amânări azi` : undefined}>Acum</Label>
        {n ? (
          <div className="next">
            <div>
              <div className="when">{n.state === "active" ? "ACUM" : STATE_RO[n.state].toUpperCase()} · {hm(n.due_at)}{n.window_end ? `–${hm(n.window_end)}` : ""}</div>
              <div className="what">{n.title}</div>
            </div>
            <button className="btn primary" onClick={() => done(n.id)}>Făcut</button>
          </div>
        ) : (
          <div className="next"><div className="muted">Nimic programat. Liber.</div>
            <button className="btn small" onClick={() => onAdd("commitment")}>Plănuiește</button></div>
        )}
        {open.length > 1 && (
          <div className="rows" style={{ borderTop: 0 }}>
            {open.filter((c) => c.id !== n?.id).slice(0, 4).map((c) => (
              <div className="row" key={c.id}>
                <span className="meta faint">{hm(c.due_at)}</span>
                <div className="grow t">{c.title}</div>
                {c.state !== "planned" && <span className={`state ${c.state}`}>{STATE_RO[c.state]}</span>}
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="section">
        <Label idx="02" right={<button className="btn ghost small" onClick={() => go("bani")}>Bani →</button>}>Bani</Label>
        {data && (
          <div className="grid-2">
            <div className="stat"><div className="k">Azi</div><div className="v"><Money minor={-data.money.today_out} /></div>
              <div className="d">{data.money.today_in ? <>intrat <Money minor={data.money.today_in} /></> : "nimic intrat"}</div></div>
            <div className="stat"><div className="k">Luna asta</div><div className="v"><Money minor={-data.money.month_out} /></div>
              <div className="d">intrat <Money minor={data.money.month_in} /></div></div>
            <div className="stat" style={{ gridColumn: "1 / -1", borderRight: 0, paddingRight: 0 }}>
              <div className="between"><div className="k">Spre 30.000 €</div><div className="pill">{data.money.goal.pct}%</div></div>
              <div className="bar signal"><i style={{ width: `${Math.min(100, data.money.goal.pct)}%` }} /></div>
            </div>
          </div>
        )}
      </section>

      <section className="section">
        <Label idx="03">Corp</Label>
        {data && (
          <div className="row button" onClick={() => go("corp")} role="button">
            <div className="grow">
              <div className="between"><span>Mâncare</span><span className="meta">{data.food.kcal_mid} / {data.food.target} kcal</span></div>
              <div className="bar"><i style={{ width: `${Math.min(100, data.food.pct)}%` }} /></div>
            </div>
          </div>
        )}
      </section>

      {data?.bus && !data.bus.error && (
        <section className="section">
          <Label idx="04">Autobuz · {data.bus.dest?.split("(")[0]}</Label>
          <div className="row"><Icon name="bus" /><div className="grow">{data.bus.message}</div></div>
        </section>
      )}

      {data?.last_message && (
        <section className="section">
          <Label idx="05" right={<button className="btn ghost small" onClick={() => go("chat")}>Chat →</button>}>Ultimul mesaj</Label>
          <div className="bubble-last"><span className="faint mono" style={{ fontSize: 12 }}>{hm(data.last_message.ts)}</span>{"  "}{data.last_message.text}</div>
        </section>
      )}
    </>
  );
}
