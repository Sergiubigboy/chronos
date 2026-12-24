import { useState } from "react";
import { act } from "../lib/api";
import { cap, shortDate } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { Icon } from "./Icon";
import { Empty, Money as M, Section, Sheet } from "./ui";

export type Bill = { id: number; name: string; direction: "in" | "out"; amount_minor: number; currency: string; next_date: string; auto: number; days: number; every_text: string };
export type Forecast = { have_minor: number; bills_out_minor: number; bills_in_minor: number; usual_day_minor: number; end_minor: number; days_left: number;
  budget_minor: number | null; per_day_minor: number | null };

const when = (b: Bill) => (b.days < 0 ? `trebuia pe ${shortDate(b.next_date)}` : b.days === 0 ? "azi" : b.days === 1 ? "mâine" : `pe ${shortDate(b.next_date)}`);

export function Ahead({ f }: { f: Forecast }) {
  if (!f.usual_day_minor && !f.bills_out_minor && !f.bills_in_minor && !f.budget_minor) return null;
  return (
    <Section title="Până la final de lună">
      <p className={`ahead-n ${f.end_minor < 0 ? "bad" : ""}`}>≈ <M minor={f.end_minor} round /></p>
      <p className="muted">Cam atât îți rămâne, dacă o zi obișnuită te costă <M minor={f.usual_day_minor} round />
        {f.bills_out_minor > 0 && <> și mai plătești <M minor={f.bills_out_minor} round /></>}{f.bills_in_minor > 0 && <>, iar <M minor={f.bills_in_minor} round /> mai intră</>}.</p>
      {f.budget_minor && f.per_day_minor !== null && <p className="note">{f.per_day_minor > 0 ? <>Din buget mai ai <b><M minor={f.per_day_minor} round /></b> pe zi.</> : <>Ai trecut de bugetul de <M minor={f.budget_minor} round />.</>}</p>}
    </Section>
  );
}

/** What repeats by itself: rent, subscriptions, the phone, a salary. */
export function Bills({ bills }: { bills: Bill[] }) {
  const [sel, setSel] = useState<number | null>(null);
  const [sure, setSure] = useState(false);
  const b = bills.find((x) => x.id === sel);
  const run = async (tool: string, args: Record<string, unknown>) => { if ((await act(tool, args)).ok) setSel(null); };
  return (
    <Section title="Se repetă">
      {!bills.length && <Empty>Spune „plătesc Netflix 40 de lei pe 18, în fiecare lună” și Kairo ține minte, te anunță și le pune în prognoză.</Empty>}
      <ul className="lines">{bills.map((x) => (
        <li key={x.id}><button className="line" onClick={() => { setSure(false); setSel(x.id); }}>
          <span className="grow"><span className="t">{x.name}</span><span className={`sub ${x.days < 0 ? "bad" : ""}`}>{when(x)}{x.auto ? ", se ia singur" : ""}</span></span>
          <span className={`v ${x.direction === "in" ? "good" : ""}`}><M minor={x.direction === "in" ? x.amount_minor : -x.amount_minor} cur={x.currency} sign /></span><Icon name="chevron" size={16} /></button></li>
      ))}</ul>
      {bills.length > 0 && <div className="chips"><button className="chip" onClick={() => openTalk("text")}>+ încă una</button></div>}
      {b && (
        <Sheet open onClose={() => setSel(null)} title={b.name}>
          <p className="sheet-sub"><M minor={b.amount_minor} cur={b.currency} /> {b.every_text}. {cap(when(b))}{b.auto ? ", o notez singur" : ""}.</p>
          <button className="btn primary wide" onClick={() => run("bills_paid", { id: b.id })}>{b.direction === "in" ? "Au venit" : "Am plătit"}</button>
          <button className="btn wide" onClick={() => run("bills_paid", { id: b.id, skip: true })}>Nu de data asta</button>
          <button className="btn quiet wide danger-text" onClick={() => (sure ? run("bills_stop", { id: b.id }) : setSure(true))}>{sure ? "Sigur? Nu te mai anunț" : "Nu se mai repetă"}</button>
          <p className="hint">Suma sau ziua le schimbi spunând, de exemplu „Netflix e 45 acum”.</p>
        </Sheet>
      )}
    </Section>
  );
}
