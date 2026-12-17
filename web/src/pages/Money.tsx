import { FormEvent, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { relDay } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { Spark } from "../components/Spark";
import { Empty, Label, Money as M, Sheet } from "../components/ui";

/* Money = projects. Every leu belongs to one (Personal is a project too); stock and sales live inside
   the business projects. Accounts only say where the money physically is. */

type Tx = { id: number; date: string; direction: "in" | "out"; amount_minor: number; kind: string; category: string; note: string; account: string; project: string; project_name: string };
type Proj = { id: number; slug: string; name: string; kind: string; note: string; income: number; spent: number; profit_minor: number;
  stock_minor: number; month_in: number; month_out: number; month_profit: number; stock_items: number; stock_qty: number; last_date: string | null };
type Ov = {
  total_minor: number; accounts: { id: number; name: string; balance_minor: number; currency: string }[];
  net_worth: { total_minor: number; liquid_minor: number; stock_minor: number; pending_minor: number; owed_minor: number; owe_minor: number };
  goal: { pct: number; have_eur_minor: number; goal_eur_minor: number; days_left: number; needed_per_month_eur_minor: number };
  in_minor: number; out_minor: number; projects: Proj[]; transactions: Tx[];
  debts: { debts: { id: number; person: string; direction: string; amount_minor: number; reason: string }[] };
  series: { date: string; total_minor: number }[];
};

export function Money() {
  const { data } = useData<Ov>("/api/finance/overview?period=month");
  const [add, setAdd] = useState(false);
  if (!data) return null;
  const g = data.goal;
  const personal = data.projects.find((p) => p.kind === "personal");
  const biz = data.projects.filter((p) => p.kind !== "personal");
  const active = biz.filter((p) => p.income || p.spent || p.stock_minor);
  const idle = biz.filter((p) => !(p.income || p.spent || p.stock_minor));
  const debts = data.debts.debts;

  return (
    <>
      <div className="topbar"><h1>Bani</h1>
        <div className="actions"><button className="btn small" onClick={() => setAdd(true)}><Icon name="plus" size={16} />Notează</button></div>
      </div>

      <section className="section">
        <div className="faint mono caps">Ce ai, cu tot cu stoc și datorii</div>
        <div className="hero-num" style={{ marginTop: 6 }}><M minor={data.net_worth.total_minor} /></div>
        <Spark values={data.series.map((s) => s.total_minor)} />
        <div className="goal mt"><span>Spre 30.000 € · {g.days_left} zile</span><span className="num">{g.pct}%</span></div>
        <div className="goal-track"><i style={{ width: `${Math.min(100, g.pct)}%` }} /></div>
        <p className="muted" style={{ fontSize: 13.5, marginTop: 8 }}>Ritm necesar: <M minor={g.needed_per_month_eur_minor} cur="EUR" /> pe lună.</p>
      </section>

      <section className="section">
        <Label idx="01" right={<span className="num">luna asta</span>}>Proiecte</Label>
        <div className="projects">
          {active.map((p) => <ProjectCard key={p.id} p={p} />)}
          {personal && <ProjectCard p={personal} />}
        </div>
        {idle.length > 0 && <div className="chips mt">{idle.map((p) => (
          <button key={p.id} className="chip" onClick={() => go("bani", p.slug)}>{p.name}</button>
        ))}<button className="chip" onClick={() => openTalk("text")}>+ proiect nou</button></div>}
      </section>

      <section className="section">
        <Label idx="02" right={<M minor={data.total_minor} />}>Unde sunt banii</Label>
        <div className="rows">
          {data.accounts.map((a) => (
            <div className="row" key={a.id}><div className="grow">{a.name}</div><span className="meta"><M minor={a.balance_minor} cur={a.currency} /></span></div>
          ))}
          {data.net_worth.stock_minor > 0 && <div className="row"><div className="grow muted">Marfă pe raft (la cost)</div><span className="meta"><M minor={data.net_worth.stock_minor} /></span></div>}
          {data.net_worth.pending_minor > 0 && <div className="row"><div className="grow muted">Bani pe drum din vânzări</div><span className="meta"><M minor={data.net_worth.pending_minor} /></span></div>}
        </div>
      </section>

      {debts.length > 0 && (
        <section className="section">
          <Label idx="03">Oameni</Label>
          <div className="rows">
            {debts.map((d) => (
              <div className="row" key={d.id}>
                <div className="grow"><div className="t">{d.direction === "owed_to_me" ? `${d.person} îți dă` : `Îi dai lui ${d.person}`}</div>
                  {d.reason && <div className="sub">{d.reason}</div>}</div>
                <span className={`meta ${d.direction === "owed_to_me" ? "good" : ""}`}><M minor={d.amount_minor} /></span>
                <button className="btn small ghost" onClick={async () => { const r = await api.tool("finance_settle_debt", { id: d.id }); toast(r.message); }}>Rezolvat</button>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="section">
        <Label idx={debts.length ? "04" : "03"}>Ultimele mișcări</Label>
        <TxList txs={data.transactions.slice(0, 12)} showProject />
      </section>

      <Sheet open={add} onClose={() => setAdd(false)} title="Notează bani"><Expense projects={data.projects} onDone={() => setAdd(false)} /></Sheet>
    </>
  );
}

function ProjectCard({ p }: { p: Proj }) {
  const net = p.month_in - p.month_out;
  return (
    <button className={`project ${p.kind}`} onClick={() => go("bani", p.slug)}>
      <div className="between"><span className="pname">{p.name}</span><Icon name="send" size={16} /></div>
      <div className={`pnum num ${p.kind === "personal" ? "" : net > 0 ? "good" : ""}`}>
        {p.kind === "personal" ? <M minor={-p.month_out} /> : <M minor={net} sign />}
      </div>
      <div className="psub">
        {p.kind === "personal" ? "cheltuit luna asta" : <>
          intrat <M minor={p.month_in} /> · ieșit <M minor={p.month_out} />
          {p.stock_qty > 0 && <><br />{p.stock_qty} {p.stock_qty === 1 ? "bucată" : "bucăți"} pe stoc</>}
        </>}
      </div>
    </button>
  );
}

function TxList({ txs, showProject }: { txs: Tx[]; showProject?: boolean }) {
  let last = "";
  if (!txs.length) return <Empty>Nimic încă. Spune „am dat 45 pe filament” și apare aici.</Empty>;
  return (
    <div className="rows">
      {txs.map((t) => {
        const head = t.date !== last ? (last = t.date) : null;
        return (
          <div key={t.id}>
            {head && <div className="tx-day">{relDay(t.date)}</div>}
            <div className="row">
              <div className="grow"><div className="t">{t.note || t.category || "—"}</div>
                <div className="sub">{[showProject && t.kind !== "transfer" ? t.project_name : null, t.category, t.account].filter(Boolean).join(" · ")}</div></div>
              <span className={`meta tx-amt ${t.direction}`}><M minor={t.direction === "out" ? -t.amount_minor : t.amount_minor} sign={t.direction === "in"} /></span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

type Detail = {
  project: Proj; items: { id: number; name: string; qty_remaining: number; unit_cost_minor: number; estimated_value_minor: number; days_in_stock: number | null }[];
  sales: { id: number; name: string; qty: number; total_minor: number; profit_minor: number; status: string; platform: string; date_sold: string }[];
  stock_cost_minor: number; pending_minor: number; transactions: Tx[]; categories: { c: string; s: number }[];
};

export function Project({ slug }: { slug: string }) {
  const { data } = useData<Detail>(`/api/finance/project/${encodeURIComponent(slug)}`);
  const [add, setAdd] = useState(false);
  if (!data) return null;
  const p = data.project;
  const personal = p.kind === "personal";
  let n = 0;
  const idx = () => String(++n).padStart(2, "0");
  return (
    <>
      <div className="topbar">
        <button className="btn ghost small" onClick={() => go("bani")}><Icon name="back" size={18} />Bani</button>
        <div className="actions"><button className="btn small" onClick={() => setAdd(true)}><Icon name="plus" size={16} />Notează</button></div>
      </div>
      <h2 className="title">{p.name}</h2>
      {p.note && <p className="lede">{p.note}</p>}

      <div className="grid-2 mt">
        <div className="stat"><div className="k">Luna asta</div>
          <div className="v">{personal ? <M minor={-p.month_out} /> : <M minor={p.month_in - p.month_out} sign />}</div>
          <div className="d">{personal ? "cheltuit" : <>intrat <M minor={p.month_in} /> · ieșit <M minor={p.month_out} /></>}</div></div>
        <div className="stat"><div className="k">{personal ? "De la început" : "Profit total"}</div>
          <div className="v">{personal ? <M minor={-p.spent} /> : <M minor={p.profit_minor} sign />}</div>
          <div className="d">{personal ? "cheltuit" : "cu stocul la cost"}</div></div>
      </div>

      {data.categories.length > 0 && (
        <section className="section">
          <Label idx={idx()}>Pe ce s-a dus luna asta</Label>
          <div className="rows">{data.categories.map((c) => {
            const max = data.categories[0].s || 1;
            return (
              <div className="row cat" key={c.c}><div className="grow"><div className="t">{c.c}</div>
                <div className="bar"><i style={{ width: `${(100 * c.s) / max}%` }} /></div></div>
                <span className="meta"><M minor={c.s} /></span></div>
            );
          })}</div>
        </section>
      )}

      {!personal && (
        <section className="section">
          <Label idx={idx()} right={data.stock_cost_minor ? <M minor={data.stock_cost_minor} /> : undefined}>Stoc</Label>
          {data.items.length ? (
            <div className="rows">{data.items.map((i) => (
              <div className="row" key={i.id}>
                <span className="meta qty">{i.qty_remaining}×</span>
                <div className="grow"><div className="t">{i.name}</div>
                  <div className="sub">{i.days_in_stock != null ? `de ${i.days_in_stock} zile` : ""} · <M minor={i.unit_cost_minor} /> bucata</div></div>
                <span className="meta"><M minor={i.unit_cost_minor * i.qty_remaining} /></span>
              </div>
            ))}</div>
          ) : <Empty>Nimic pe raft. „Am luat 3 booster box-uri cu 690” și apare aici.</Empty>}
        </section>
      )}

      {!personal && data.sales.length > 0 && (
        <section className="section">
          <Label idx={idx()} right={data.pending_minor ? <>pe drum <M minor={data.pending_minor} /></> : undefined}>Vânzări</Label>
          <div className="rows">{data.sales.slice(0, 15).map((s) => (
            <div className="row" key={s.id}>
              <div className="grow"><div className="t">{s.qty > 1 ? `${s.qty}× ` : ""}{s.name}</div>
                <div className="sub">{relDay(s.date_sold)}{s.platform ? ` · ${s.platform}` : ""}{s.status === "pending" ? " · aștept banii" : ""}</div></div>
              <div className="meta right"><M minor={s.total_minor} /><div className="sub good">profit <M minor={s.profit_minor} sign /></div></div>
            </div>
          ))}</div>
        </section>
      )}

      <section className="section">
        <Label idx={idx()}>Mișcări</Label>
        <TxList txs={data.transactions} />
      </section>

      <Sheet open={add} onClose={() => setAdd(false)} title={`Notează · ${p.name}`}><Expense fixed={p.slug} onDone={() => setAdd(false)} /></Sheet>
    </>
  );
}

function Expense({ projects, fixed, onDone }: { projects?: Proj[]; fixed?: string; onDone: () => void }) {
  const [dir, setDir] = useState<"out" | "in">("out");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [accounts, setAccounts] = useState<{ id: number; name: string }[]>([]);
  const [account, setAccount] = useState("");
  const [project, setProject] = useState(fixed || "");
  const [err, setErr] = useState("");
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    api.tool<{ ok: boolean; message: string; accounts: { id: number; name: string }[] }>("finance_accounts").then((r) => { setAccounts(r.accounts); setAccount(r.accounts[0]?.name || ""); });
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = parseFloat(amount.replace(",", "."));
    if (!v) { setErr("Scrie o sumă."); return; }
    const r = await api.tool("finance_add_transaction", { amount: v, direction: dir, note, account, project: project || undefined });
    if (!r.ok) { setErr(r.message); return; }
    toast(r.message.replace(" Scrie „anulează” dacă am greșit.", ""), true);
    onDone();
  }
  return (
    <form onSubmit={submit}>
      <p className="faint" style={{ fontSize: 13, margin: "0 0 12px" }}>Mai repede: apasă butonul din mijloc și spune „am dat 45 pe filament”.</p>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button type="button" aria-pressed={dir === "out"} onClick={() => setDir("out")}>Cheltuială</button>
        <button type="button" aria-pressed={dir === "in"} onClick={() => setDir("in")}>Încasare</button>
      </div>
      <input ref={ref} className="input amount-input" inputMode="decimal" placeholder="0" aria-label="Suma în lei"
        value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^\d.,]/g, ""))} />
      <label className="field mt"><span>{dir === "out" ? "Pe ce" : "De la"}</span>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={dir === "out" ? "filament, kebab, benzină…" : "client, vânzare…"} />
      </label>
      {accounts.length > 1 && (
        <div className="field"><span>Cont</span>
          <div className="chips">{accounts.map((a) => <button type="button" key={a.id} className="chip" aria-pressed={account === a.name} onClick={() => setAccount(a.name)}>{a.name}</button>)}</div>
        </div>
      )}
      {!fixed && projects && (
        <div className="field"><span>Proiect</span>
          <div className="chips">
            <button type="button" className="chip" aria-pressed={project === ""} onClick={() => setProject("")}>îl ghicește Kairo</button>
            {projects.map((p) => <button type="button" key={p.slug} className="chip" aria-pressed={project === p.slug} onClick={() => setProject(p.slug)}>{p.name}</button>)}
          </div>
        </div>
      )}
      {err && <div className="err">{err}</div>}
      <button className="btn primary" style={{ width: "100%" }}>Salvează</button>
    </form>
  );
}
