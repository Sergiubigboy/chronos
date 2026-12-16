import { useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { relDay } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { Spark } from "../components/Spark";
import { Empty, Label, Money as M } from "../components/ui";

type Tx = { id: number; date: string; direction: "in" | "out"; amount_minor: number; currency: string; kind: string; category: string; note: string; account: string; project: string; project_name: string };
type Ov = {
  label: string; in_minor: number; out_minor: number; net_minor: number; total_minor: number;
  accounts: { id: number; name: string; balance_minor: number; currency: string }[];
  projects: { slug: string; name: string; income: number; spent: number; profit_minor: number; stock_minor: number }[];
  net_worth: { total_minor: number; liquid_minor: number; stock_minor: number; pending_minor: number; owed_minor: number; owe_minor: number };
  goal: { pct: number; have_eur_minor: number; goal_eur_minor: number; days_left: number; needed_per_month_eur_minor: number; deadline: string };
  top_categories: { c: string; s: number }[];
  transactions: Tx[];
  stock: { items: { id: number; name: string; qty_remaining: number; unit_cost_minor: number; days_in_stock: number; project_name: string }[]; sales: any[]; stock_cost_minor: number; pending_minor: number };
  debts: { debts: { id: number; person: string; direction: string; amount_minor: number; reason: string }[] };
  series: { date: string; total_minor: number }[];
};
const PERIODS = [["week", "Săptămâna"], ["month", "Luna"], ["year", "Anul"]] as const;

export function Money({ onAdd }: { onAdd: () => void }) {
  const [period, setPeriod] = useState<string>("month");
  const [tab, setTab] = useState<"tx" | "proj" | "stock" | "debts">("tx");
  const [shown, setShown] = useState(20);
  const { data, reload } = useData<Ov>(`/api/finance/overview?period=${period}`);

  async function del(id: number) {
    const r = await api.tool("finance_delete_transaction", { id });
    toast(r.message); reload();
  }

  if (!data) return <div className="topbar"><h1>Bani</h1></div>;
  const g = data.goal;
  let lastDay = "";

  return (
    <>
      <div className="topbar"><h1>Bani</h1>
        <div className="actions"><button className="btn small" onClick={onAdd}><Icon name="plus" size={16} />Adaugă</button></div>
      </div>

      <section className="section">
        <div className="faint mono" style={{ fontSize: 12, letterSpacing: ".06em" }}>ÎN CONTURI</div>
        <div className="hero-num" style={{ marginTop: 6 }}><M minor={data.total_minor} /></div>
        <Spark values={data.series.map((s) => s.total_minor)} />
        <div className="rows mt">
          {data.accounts.map((a) => (
            <div className="row" key={a.id}><div className="grow t">{a.name}</div><span className="meta"><M minor={a.balance_minor} cur={a.currency} /></span></div>
          ))}
        </div>
      </section>

      <section className="section">
        <Label idx="01">Obiectiv 2027</Label>
        <div className="goal"><span><M minor={g.have_eur_minor} cur="EUR" /> din <M minor={g.goal_eur_minor} cur="EUR" /></span><span className="mono">{g.pct}%</span></div>
        <div className="goal-track"><i style={{ width: `${Math.max(0.5, Math.min(100, g.pct))}%` }} /></div>
        <p className="muted" style={{ fontSize: 13.5, marginTop: 10 }}>
          Ritm necesar: <span className="mono">{Math.round(g.needed_per_month_eur_minor / 100).toLocaleString("ro-RO")} €</span> pe lună, {g.days_left} zile rămase.
          Averea include stocul la cost, banii pe drum și datoriile.
        </p>
      </section>

      <section className="section">
        <Label idx="02">Flux</Label>
        <div className="seg" style={{ marginBottom: 12 }}>
          {PERIODS.map(([k, l]) => <button key={k} aria-pressed={period === k} onClick={() => setPeriod(k)}>{l}</button>)}
        </div>
        <div className="grid-2">
          <div className="stat"><div className="k">Ieșit</div><div className="v"><M minor={-data.out_minor} /></div></div>
          <div className="stat"><div className="k">Intrat</div><div className="v"><M minor={data.in_minor} /></div></div>
        </div>
        {data.top_categories.length > 0 && (
          <div className="rows" style={{ borderTop: 0 }}>
            {data.top_categories.map((c) => (
              <div className="row" key={c.c}>
                <div className="grow"><div className="between"><span>{c.c}</span><span className="meta"><M minor={c.s} /></span></div>
                  <div className="bar"><i style={{ width: `${(c.s / (data.top_categories[0].s || 1)) * 100}%`, background: "var(--muted)" }} /></div></div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="section">
        <Label idx="03">Detalii</Label>
        <div className="chips" style={{ marginBottom: 8 }}>
          {([["tx", "Tranzacții"], ["proj", "Proiecte"], ["stock", "Stoc"], ["debts", "Datorii"]] as const).map(([k, l]) =>
            <button key={k} className="chip" aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        </div>

        {tab === "tx" && (data.transactions.length ? (
          <div>
            {data.transactions.slice(0, shown).map((t) => {
              const head = t.date !== lastDay ? (lastDay = t.date, <div key={`d${t.date}`} className="faint mono" style={{ fontSize: 11.5, padding: "14px 0 4px", letterSpacing: ".05em" }}>{relDay(t.date).toUpperCase()}</div>) : null;
              return (
                <div key={t.id}>
                  {head}
                  <div className="row">
                    <div className="grow">
                      <div className="t">{t.note || t.category || (t.direction === "in" ? "încasare" : "cheltuială")}</div>
                      <div className="sub">{[t.project_name !== "Personal" ? t.project_name : null, t.category, t.account, t.kind !== "normal" ? t.kind : null].filter(Boolean).join(" · ")}</div>
                    </div>
                    <span className={`meta tx-amt ${t.direction}`}><M minor={t.direction === "in" ? t.amount_minor : -t.amount_minor} sign cur={t.currency} /></span>
                    <button className="btn icon ghost small" aria-label="Șterge" onClick={() => del(t.id)}><Icon name="close" size={16} /></button>
                  </div>
                </div>
              );
            })}
            {data.transactions.length > shown && <button className="btn ghost mt" style={{ width: "100%" }} onClick={() => setShown(shown + 40)}>Mai multe</button>}
          </div>
        ) : <Empty>Nicio tranzacție încă. Apasă ＋ sau scrie-mi „am dat 45 pe filament”.</Empty>)}

        {tab === "proj" && (
          <div className="rows">
            {data.projects.filter((p) => p.slug !== "personal").map((p) => (
              <div className="row" key={p.slug}>
                <div className="grow"><div className="t">{p.name}</div>
                  <div className="sub">intrat <M minor={p.income} /> · ieșit <M minor={p.spent} />{p.stock_minor ? <> · stoc <M minor={p.stock_minor} /></> : null}</div></div>
                <span className={`meta ${p.profit_minor >= 0 ? "good" : "bad"}`}><M minor={p.profit_minor} sign /></span>
              </div>
            ))}
            {!data.projects.some((p) => p.slug !== "personal") && <Empty>Nicio mișcare pe proiecte în perioada asta.</Empty>}
          </div>
        )}

        {tab === "stock" && (
          <>
            <div className="grid-2">
              <div className="stat"><div className="k">Pe raft (cost)</div><div className="v"><M minor={data.stock.stock_cost_minor} /></div></div>
              <div className="stat"><div className="k">Bani pe drum</div><div className="v"><M minor={data.stock.pending_minor} /></div></div>
            </div>
            <div className="rows" style={{ borderTop: 0 }}>
              {data.stock.items.map((i) => (
                <div className="row" key={i.id}>
                  <div className="grow"><div className="t">{i.name}</div><div className="sub">{i.project_name} · {i.days_in_stock ?? "?"} zile pe raft</div></div>
                  <span className="meta">{i.qty_remaining}× <M minor={i.unit_cost_minor} /></span>
                </div>
              ))}
              {!data.stock.items.length && <Empty>Stocul e gol. „Am cumpărat 3 boostere cu 270” îl umple.</Empty>}
            </div>
          </>
        )}

        {tab === "debts" && (
          <div className="rows">
            {data.debts.debts.map((d) => (
              <div className="row" key={d.id}>
                <div className="grow"><div className="t">{d.person}</div><div className="sub">{d.direction === "owed_to_me" ? "îți datorează" : "îi datorezi"}{d.reason ? ` · ${d.reason}` : ""}</div></div>
                <span className={`meta ${d.direction === "owed_to_me" ? "good" : "bad"}`}><M minor={d.amount_minor} /></span>
                <button className="btn small" onClick={async () => { const r = await api.tool("finance_settle_debt", { id: d.id }); toast(r.message); reload(); }}>Rezolvat</button>
              </div>
            ))}
            {!data.debts.debts.length && <Empty>Nicio datorie deschisă.</Empty>}
          </div>
        )}
      </section>
    </>
  );
}
