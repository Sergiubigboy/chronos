import { useEffect, useRef, useState } from "react";
import { act, api, MONEY_UNDO } from "../lib/api";
import { useData, useLive } from "../lib/live";
import { go } from "../lib/nav";
import { cap, count, relDay } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { toast } from "../lib/toast";
import { Ahead, Bill, Bills, Forecast } from "../components/Bills";
import { Chart } from "../components/Chart";
import { Icon } from "../components/Icon";
import { Account, AccountSheet, AddMoney, Item, SellSheet, Tx, TxSheet } from "../components/MoneyForms";
import { Hours, Orders, StudioData, Workshop } from "../components/Studio";
import { Empty, Money as M, PageHead, Section, Sheet, Waiting } from "../components/ui";

/* Money = projects. Every leu belongs to one (Personal is a project too); stock and sales live inside
   the business projects. Accounts only say where the money physically is. */

type Proj = { id: number; slug: string; name: string; kind: string; note: string; income: number; spent: number; profit_minor: number;
  stock_minor: number; month_in: number; month_out: number; month_profit: number; stock_items: number; stock_qty: number; last_date: string | null };
type Ov = {
  total_minor: number; accounts: Account[]; categories: string[];
  net_worth: { total_minor: number; liquid_minor: number; stock_minor: number; pending_minor: number; owed_minor: number; owe_minor: number };
  goal: { pct: number; have_eur_minor: number; goal_eur_minor: number; days_left: number; needed_per_month_eur_minor: number; pace_per_month_eur_minor: number | null };
  in_minor: number; out_minor: number; projects: Proj[]; transactions: Tx[];
  debts: { debts: { id: number; person: string; direction: string; amount_minor: number; reason: string }[] };
  series: { date: string; total_minor: number }[]; bills: Bill[]; forecast: Forecast;
};
const OVERVIEW = "/api/finance/overview?period=month";

export function Money() {
  const { data, error, reload } = useData<Ov>(OVERVIEW, ["tool"]);
  const [add, setAdd] = useState(false);
  const [acc, setAcc] = useState<Account | null>(null);
  if (!data) return <Waiting error={error} retry={reload} title="Bani" />;
  const g = data.goal, w = data.net_worth;
  const busy = (p: Proj) => p.income || p.spent || p.stock_minor;
  const active = data.projects.filter((p) => p.kind === "personal" || busy(p));
  const idle = data.projects.filter((p) => !active.includes(p));
  const most = Math.max(1, ...active.flatMap((p) => [p.month_in, p.month_out]));
  const pace = g.pace_per_month_eur_minor;
  const extra = [w.stock_minor > 0 && "marfă", w.pending_minor > 0 && "bani pe drum", (w.owed_minor > 0 || w.owe_minor > 0) && "datorii"].filter(Boolean) as string[];

  return (
    <div className="money-page">
      <PageHead title="Bani"><button className="btn small" onClick={() => setAdd(true)}><Icon name="plus" size={18} />Notează</button></PageHead>

      <section className="worth">
        <p className="worth-n"><M minor={w.total_minor} /></p>
        <p className="muted">Tot ce ai{extra.length ? `, cu ${extra.join(", ").replace(/, ([^,]*)$/, " și $1")}` : ""}. Luna asta au intrat <M minor={data.in_minor} round /> și au ieșit <M minor={data.out_minor} round />.</p>
        <Chart label="În conturi, ultimele 90 de zile" points={data.series.slice(Math.max(0, data.series.findIndex((s) => s.total_minor !== 0) - 1)).map((s) => ({ date: s.date, v: s.total_minor }))} value={(v) => <M minor={v} round />} />
      </section>

      <section className="goal">
        <div className="goal-top"><span>Spre <M minor={g.goal_eur_minor} cur="EUR" /></span><b>{String(g.pct).replace(".", ",")}%</b></div>
        <div className="goal-bar"><i style={{ width: `${Math.max(1, Math.min(100, g.pct))}%` }} /></div>
        <p className="muted">Mai sunt {count(g.days_left, "zi", "zile")}. Trebuie <M minor={g.needed_per_month_eur_minor} cur="EUR" round /> pe lună{pace !== null && <>, iar ritmul tău de acum e <span className={pace >= g.needed_per_month_eur_minor ? "good" : pace < 0 ? "bad" : ""}><M minor={pace} cur="EUR" round /></span></>}.</p>
      </section>

      <Section title="Proiecte" right="luna asta">
        <ul className="projects">
          {active.map((p) => <li key={p.id}><ProjectRow p={p} most={most} /></li>)}
        </ul>
        <div className="chips">{idle.map((p) => <button key={p.id} className="chip" onClick={() => go("bani", p.slug)}>{p.name}</button>)}
          <button className="chip" onClick={() => openTalk("text")}>+ proiect nou</button></div>
      </Section>

      <Ahead f={data.forecast} />
      <Bills bills={data.bills} />

      <Section title="Unde sunt banii" right={<M minor={data.total_minor} />}>
        <ul className="lines">
          {data.accounts.map((a) => (
            <li key={a.id}><button className="line" onClick={() => setAcc(a)}><span className="grow">{a.name}</span><span className={`v ${a.balance_minor < 0 ? "bad" : ""}`}><M minor={a.balance_minor} cur={a.currency} /></span><Icon name="chevron" size={16} /></button></li>
          ))}
          {w.stock_minor > 0 && <li className="line"><span className="grow muted">Marfă, la cât a costat</span><span className="v"><M minor={w.stock_minor} /></span></li>}
          {w.pending_minor > 0 && <li className="line"><span className="grow muted">Pe drum, din vânzări</span><span className="v"><M minor={w.pending_minor} /></span></li>}
        </ul>
      </Section>

      {data.debts.debts.length > 0 && (
        <Section title="Oameni">
          <ul className="lines">{data.debts.debts.map((d) => (
            <li className="line" key={d.id}>
              <span className="grow"><span className="t">{d.direction === "owed_to_me" ? `${d.person} îți dă` : `Îi dai lui ${d.person}`} <M minor={d.amount_minor} /></span>
                {d.reason && <span className="sub">{d.reason}</span>}</span>
              <button className="btn small" onClick={() => act("finance_settle_debt", { id: d.id }, MONEY_UNDO)}>{d.direction === "owed_to_me" ? "Mi-a dat" : "I-am dat"}</button>
            </li>
          ))}</ul>
        </Section>
      )}

      <Moves first={data.transactions} ov={data} />

      <Sheet open={add} onClose={() => setAdd(false)} title="Notează bani"><AddMoney accounts={data.accounts} projects={data.projects} onDone={() => setAdd(false)} /></Sheet>
      {acc && <AccountSheet account={acc} accounts={data.accounts} onClose={() => setAcc(null)} />}
    </div>
  );
}

function ProjectRow({ p, most }: { p: Proj; most: number }) {
  const net = p.month_in - p.month_out;
  const personal = p.kind === "personal";
  const both = p.month_in > 0 && p.month_out > 0;
  const sub = [!p.month_in && !p.month_out && "nimic luna asta", p.stock_qty > 0 && `${count(p.stock_qty, "bucată", "bucăți")} pe stoc`].filter(Boolean).join(", ");
  return (
    <button className="project" onClick={() => go("bani", p.slug)}>
      <span className="p-name">{p.name}</span>
      <span className={`p-net ${!personal && net > 0 ? "good" : ""}`}><M minor={net} sign={!personal} /></span>
      <span className="p-bars" aria-hidden="true">
        <i className="in" style={{ width: `${(100 * p.month_in) / most}%` }} /><i className="out" style={{ width: `${(100 * p.month_out) / most}%` }} />
      </span>
      {(both || sub) && <span className="p-sub">{both && <>intrat <M minor={p.month_in} round />, ieșit <M minor={p.month_out} round />{sub && ", "}</>}{sub}</span>}
    </button>
  );
}

/** Every movement, newest first: search, read further back, tap to correct. */
function Moves({ first, ov, project, title = "Mișcări" }: { first: Tx[]; ov: Ov | null; project?: string; title?: string }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Tx[] | null>(null);
  const [more, setMore] = useState<Tx[]>([]);
  const [end, setEnd] = useState(false);
  const [sel, setSel] = useState<Tx | null>(null);
  const seq = useRef(0);
  const url = (offset: number, query: string) => `/api/finance/transactions?offset=${offset}${project ? `&project=${encodeURIComponent(project)}` : ""}${query ? `&q=${encodeURIComponent(query)}` : ""}`;
  const search = (query: string) => {
    const mine = ++seq.current;
    if (!query.trim()) { setFound(null); return; }
    api.get<{ transactions: Tx[] }>(url(0, query.trim())).then((r) => { if (mine === seq.current) setFound(r.transactions); }).catch((e) => toast(e.message, { bad: true }));
  };
  useEffect(() => { const h = setTimeout(() => search(q), 220); return () => clearTimeout(h); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [q]);
  useLive((e) => { if (e.type === "tool" && String(e.data?.name).startsWith("finance_")) { setMore([]); setEnd(false); if (q) search(q); } });
  const seen = new Set(first.map((t) => t.id));
  const txs = found ?? [...first, ...more.filter((t) => !seen.has(t.id))];
  const older = async () => {
    try {
      const r = await api.get<{ transactions: Tx[] }>(url(first.length + more.length, ""));
      setMore((m) => [...m, ...r.transactions]); setEnd(r.transactions.length < 80);
    } catch (e) { toast((e as Error).message, { bad: true }); }
  };
  let last = "";
  return (
    <Section title={title}>
      {(first.length > 8 || q) && <label className="search"><Icon name="search" size={18} /><input type="search" placeholder="Caută: filament, benzină, Pokémon" aria-label="Caută în mișcări" value={q} onChange={(e) => setQ(e.target.value)} /></label>}
      {!txs.length && <Empty>{found ? `Nimic cu „${q}”.` : "Nimic încă. Spune „am dat 45 pe filament” și apare aici."}</Empty>}
      <ul className="lines">
        {txs.map((t) => {
          const head = t.date !== last ? (last = t.date) : null;
          return (
            <li key={t.id}>
              {head && <h3 className="day">{cap(relDay(t.date))}</h3>}
              <button className="line" onClick={() => setSel(t)}>
                <span className="grow"><span className="t">{cap(t.note || t.category || "fără notiță")}</span>
                  <span className="sub">{[!project && t.kind !== "transfer" && t.project_name, t.kind === "transfer" ? "transfer" : t.kind === "adjust" ? "corectură" : t.category, t.account].filter(Boolean).join(", ")}</span></span>
                <span className={`v ${t.kind === "transfer" || t.kind === "adjust" ? "muted" : t.direction === "in" ? "good" : ""}`}><M minor={t.direction === "out" ? -t.amount_minor : t.amount_minor} cur={t.currency} sign /></span>
              </button>
            </li>
          );
        })}
      </ul>
      {!found && !end && first.length >= 30 && <button className="btn quiet wide" onClick={older}>Mai vechi</button>}
      {sel && ov && <TxSheet key={sel.id} tx={sel} accounts={ov.accounts} projects={ov.projects} categories={ov.categories} onClose={() => setSel(null)} />}
    </Section>
  );
}

type Detail = StudioData & {
  project: Proj; items: Item[];
  sales: { id: number; name: string; qty: number; total_minor: number; profit_minor: number; status: string; platform: string; date_sold: string }[];
  stock_cost_minor: number; pending_minor: number; transactions: Tx[]; categories: { c: string; s: number }[];
};

export function Project({ slug }: { slug: string }) {
  const { data, error, reload } = useData<Detail>(`/api/finance/project/${encodeURIComponent(slug)}`, ["tool"]);
  const { data: ov } = useData<Ov>(OVERVIEW, ["tool"]);
  const { data: day } = useData<{ work: null | { slug: string; minutes: number } }>("/api/today", ["tool"]);
  const [add, setAdd] = useState(false);
  const [sell, setSell] = useState<Item | null>(null);
  const back = { label: "Bani", go: () => go("bani") };
  if (!data) return <><PageHead title="" back={back} /><Waiting error={error} retry={reload} /></>;
  const p = data.project, personal = p.kind === "personal", net = p.month_in - p.month_out;
  const most = data.categories[0]?.s || 1;
  return (
    <>
      <PageHead title={p.name} back={back} sub={p.note || undefined}><button className="btn small" disabled={!ov} onClick={() => setAdd(true)}><Icon name="plus" size={18} />Notează</button></PageHead>

      <dl className="facts">
        <div><dt>Luna asta</dt><dd className={!personal && net > 0 ? "good" : ""}><M minor={personal ? -p.month_out : net} sign={!personal} /></dd>
          <p>{personal ? "cheltuit" : <>intrat <M minor={p.month_in} round />, ieșit <M minor={p.month_out} round /></>}</p></div>
        <div><dt>De la început</dt><dd className={!personal && p.profit_minor > 0 ? "good" : ""}><M minor={personal ? -p.spent : p.profit_minor} sign={!personal} /></dd>
          <p>{personal ? "cheltuit" : "profit, fără marfa nevândută"}</p></div>
      </dl>

      <Orders orders={data.orders} closed={data.closed} shop={p.slug === "print3d"} />
      {!personal && <Hours slug={p.slug} work={data.work} running={day?.work || null} />}
      {p.slug === "print3d" && <Workshop d={data} />}

      {!personal && (
        <Section title="Pe stoc" right={data.stock_cost_minor ? <M minor={data.stock_cost_minor} /> : undefined}>
          {data.items.length ? (
            <ul className="lines">{data.items.map((i) => (
              <li className="line" key={i.id}>
                <span className="grow"><span className="t">{i.qty_remaining > 1 ? `${i.qty_remaining} × ` : ""}{i.name}</span>
                  <span className="sub"><M minor={i.unit_cost_minor} /> bucata{i.days_in_stock != null && `, de ${count(i.days_in_stock, "zi", "zile")}`}</span></span>
                <button className="btn small" disabled={!ov} onClick={() => setSell(i)}>Am vândut</button>
              </li>
            ))}</ul>
          ) : <Empty>Nimic pe stoc. Spune „am luat 3 booster box-uri cu 690” și apare aici.</Empty>}
        </Section>
      )}

      {!personal && data.sales.length > 0 && (
        <Section title="Vânzări" right={data.pending_minor ? <>pe drum <M minor={data.pending_minor} /></> : undefined}>
          <ul className="lines">{data.sales.map((s) => (
            <li className="line" key={s.id}>
              <span className="grow"><span className="t">{s.qty > 1 ? `${s.qty} × ` : ""}{s.name}</span>
                <span className="sub">{[relDay(s.date_sold), s.platform].filter(Boolean).join(", ")}, <span className={s.profit_minor >= 0 ? "good" : "bad"}>profit <M minor={s.profit_minor} sign /></span></span></span>
              {s.status === "pending" ? <button className="btn small" onClick={() => act("finance_settle_sale", { sale_id: s.id }, MONEY_UNDO)}>Au venit <M minor={s.total_minor} /></button>
                : <span className="v"><M minor={s.total_minor} /></span>}
            </li>
          ))}</ul>
        </Section>
      )}

      {data.categories.length > 0 && (
        <Section title="Pe ce s-au dus luna asta">
          <ul className="cats">{data.categories.map((c) => (
            <li key={c.c}><span>{cap(c.c)}</span><span className="v"><M minor={c.s} /></span><i style={{ width: `${(100 * c.s) / most}%` }} /></li>
          ))}</ul>
        </Section>
      )}

      <Moves first={data.transactions} ov={ov} project={p.slug} />

      {ov && <Sheet open={add} onClose={() => setAdd(false)} title={`Notează la ${p.name}`}><AddMoney accounts={ov.accounts} projects={ov.projects} fixed={p.slug} onDone={() => setAdd(false)} /></Sheet>}
      {ov && sell && <SellSheet item={sell} project={p.slug} accounts={ov.accounts} onClose={() => setSell(null)} />}
    </>
  );
}
