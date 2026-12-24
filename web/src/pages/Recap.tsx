import { ReactNode, useState } from "react";
import { useData } from "../lib/live";
import { cap, count, dayLong } from "../lib/fmt";
import { go } from "../lib/nav";
import { Icon } from "../components/Icon";
import { Money as M, PageHead, Section, Seg, Waiting } from "../components/ui";

type R = {
  period: string; name: string; running: boolean;
  money: { in_minor: number; out_minor: number; best: { name: string; profit_minor: number } | null; categories: { c: string; s: number }[];
    biggest: { note: string; s: number } | null; sales: number; sales_minor: number };
  done: { count: number; favourite: { title: string; times: number } | null; busiest: { day: string; count: number } | null; kept: number; missed: number };
  journal: { days: number; words: number; streak: number }; gym: number; prints: { count: number; minutes: number; grams: number };
  work: { minutes: number; projects: { slug: string; name: string; minutes: number; hour_minor: number | null }[] };
  weight: { from: number; to: number } | null; months: { month: number; in_minor: number; out_minor: number; done: number }[];
};
const M1 = ["I", "F", "M", "A", "M", "I", "I", "A", "S", "O", "N", "D"];
const MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"];
const nr = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const pad = (n: number) => String(n).padStart(2, "0");

/** A month or a year, told in the few numbers that say something. Only what really happened is shown. */
export function Recap() {
  const now = new Date();
  const [period, setPeriod] = useState(`${now.getFullYear()}-${pad(now.getMonth() + 1)}`);
  const { data: r, error, reload } = useData<R>(`/api/recap?period=${period}`, ["tool"]);
  const year = period.length === 4, y = +period.slice(0, 4), m = +period.slice(5);
  const step = (d: number) => {
    if (year) return setPeriod(String(y + d));
    const x = new Date(y, m - 1 + d, 1);
    setPeriod(`${x.getFullYear()}-${pad(x.getMonth() + 1)}`);
  };
  const newest = year ? y >= now.getFullYear() : y === now.getFullYear() && m >= now.getMonth() + 1;
  const title = year ? String(y) : cap(MONTHS[m - 1]) + (y === now.getFullYear() ? "" : ` ${y}`);
  const net = r ? r.money.in_minor - r.money.out_minor : 0;
  const kg = r?.weight ? (r.weight.to - r.weight.from) / 1000 : 0;
  const facts: [string | number, ReactNode][] = !r ? [] : ([
    r.done.count > 0 && [nr(r.done.count), <>{r.done.count === 1 ? "lucru făcut" : "lucruri făcute"}{r.done.favourite && <small>cel mai des: {r.done.favourite.title}, de {r.done.favourite.times} ori</small>}</>],
    r.done.busiest && r.done.busiest.count > 3 && [r.done.busiest.count, <>într-o singură zi<small>{dayLong(r.done.busiest.day)}</small></>],
    r.done.kept + r.done.missed > 0 && [`${Math.round((100 * r.done.kept) / (r.done.kept + r.done.missed))}%`, <>din promisiuni ținute<small>{r.done.kept} din {r.done.kept + r.done.missed}</small></>],
    r.gym > 0 && [r.gym, r.gym === 1 ? "zi de sală" : "zile de sală"],
    r.work.minutes > 0 && [`${Math.round(r.work.minutes / 60)} h`, <>de lucru pe proiecte<small>{r.work.projects.slice(0, 3).map((p) => p.name).join(", ")}</small></>],
    r.prints.count > 0 && [r.prints.count, <>{r.prints.count === 1 ? "print" : "printuri"}<small>{Math.round(r.prints.minutes / 60)} ore{r.prints.grams > 0 && <>, {r.prints.grams >= 1000 ? `${(r.prints.grams / 1000).toFixed(1).replace(".", ",")} kg` : `${r.prints.grams} g`} de filament</>}</small></>],
    r.money.sales > 0 && [r.money.sales, <>{r.money.sales === 1 ? "vânzare" : "vânzări"}<small>în total <M minor={r.money.sales_minor} round /></small></>],
    r.journal.days > 0 && [r.journal.days, <>{r.journal.days === 1 ? "zi scrisă în jurnal" : "zile scrise în jurnal"}<small>{count(r.journal.words, "cuvânt", "cuvinte")}{r.journal.streak > 2 && `, ${r.journal.streak} zile la rând`}</small></>],
    Math.abs(kg) >= 0.1 && [`${kg > 0 ? "+" : "−"}${Math.abs(kg).toFixed(1).replace(".", ",")}`, "kg față de început"],
  ].filter(Boolean) as [string | number, ReactNode][]);
  const top = Math.max(1, ...(r?.months || []).flatMap((x) => [x.in_minor, x.out_minor]));

  return (
    <>
      <PageHead title={title} back={{ label: "Tu", go: () => go("tu") }}>
        <button className="icon-btn" aria-label="Înapoi în timp" onClick={() => step(-1)}><Icon name="back" /></button>
        <button className="icon-btn" aria-label="Înainte în timp" disabled={newest} onClick={() => step(1)}><Icon name="chevron" /></button>
      </PageHead>
      <Seg label="Perioada" value={year ? "an" : "luna"} options={[["luna", "Luna"], ["an", "Anul"]]}
        onChange={(v) => setPeriod(v === "an" ? String(y) : `${y}-${pad(y === now.getFullYear() ? now.getMonth() + 1 : 12)}`)} />
      {!r ? <Waiting error={error} retry={reload} /> : !facts.length && !r.money.in_minor && !r.money.out_minor ? <p className="empty recap-none">N-am nimic notat din perioada asta.</p> : (
        <div className="recap">
          {(r.money.in_minor > 0 || r.money.out_minor > 0) && (
            <section className="recap-net">
              <p className="muted">{net >= 0 ? (r.running ? "Ești pe plus cu" : "Ai rămas pe plus cu") : r.running ? "Ești pe minus cu" : "Ai rămas pe minus cu"}</p>
              <p className={`worth-n ${net > 0 ? "good" : ""}`}><M minor={Math.abs(net)} round /></p>
              <p className="muted">Au intrat <M minor={r.money.in_minor} round />, au ieșit <M minor={r.money.out_minor} round />.{r.money.best && <> Cel mai bine a mers {r.money.best.name}, cu <M minor={r.money.best.profit_minor} round />.</>}</p>
            </section>
          )}

          {year && r.months.length > 1 && (
            <figure className="year">
              <div className="year-bars">{r.months.map((x) => (
                <button key={x.month} aria-label={`${cap(MONTHS[x.month - 1])}: intrat ${Math.round(x.in_minor / 100)} lei, ieșit ${Math.round(x.out_minor / 100)} lei`} onClick={() => setPeriod(`${y}-${pad(x.month)}`)}>
                  <span className="pair"><i className="in" style={{ height: `${(100 * x.in_minor) / top}%` }} /><i className="out" style={{ height: `${(100 * x.out_minor) / top}%` }} /></span>
                  <span>{M1[x.month - 1]}</span></button>
              ))}</div>
              <figcaption className="legend"><i className="in" />intrat<i className="out" />ieșit</figcaption>
            </figure>
          )}

          <ul className="tally">{facts.map(([n, text], i) => <li key={i}><b>{n}</b><span>{text}</span></li>)}</ul>

          {r.money.categories.length > 0 && (
            <Section title="Pe ce s-au dus banii">
              <ul className="cats">{r.money.categories.map((c) => (
                <li key={c.c}><span>{cap(c.c)}</span><span className="v"><M minor={c.s} round /></span><i style={{ width: `${(100 * c.s) / r.money.categories[0].s}%` }} /></li>
              ))}</ul>
              {r.money.biggest && <p className="prose">Cea mai mare plată: {r.money.biggest.note || "fără notiță"}, <M minor={r.money.biggest.s} round />.</p>}
            </Section>
          )}

          {r.work.projects.some((p) => p.hour_minor !== null) && (
            <Section title="Cât ți-a ieșit ora">
              <ul className="lines">{r.work.projects.filter((p) => p.hour_minor !== null).map((p) => (
                <li key={p.slug}><button className="line" onClick={() => go("bani", p.slug)}><span className="grow"><span className="t">{p.name}</span><span className="sub">{Math.round(p.minutes / 60)} ore</span></span>
                  <span className={`v ${p.hour_minor! > 0 ? "good" : ""}`}><M minor={p.hour_minor!} round /></span></button></li>
              ))}</ul>
            </Section>
          )}
        </div>
      )}
    </>
  );
}
