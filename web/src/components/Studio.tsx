import { act } from "../lib/api";
import { cap, count, relDay } from "../lib/fmt";
import { Money as M, Section } from "./ui";

export type Order = { id: number; label: string; price_minor: number | null; when: string; late: boolean; status: string; platform: string };
type Spool = { id: number | null; name: string; color: string | null; grams_left: number | null; pct: number | null; loaded: boolean; low: boolean };
type Print = { id: number; job: string; result: string; ended: string; minutes: number | null; grams: number | null; order_what: string | null };
export type StudioData = { orders: Order[]; closed: Order[]; filament: Spool[]; prints: Print[]; print_month: { count: number; minutes: number; grams: number } | null;
  work: { minutes: number; hour_minor: number | null } | null };

const span = (m: number) => [m >= 60 && `${Math.floor(m / 60)} h`, (m % 60 > 0 || m < 60) && `${m % 60} min`].filter(Boolean).join(" ");

export function Orders({ orders, closed, shop }: { orders: Order[]; closed: Order[]; shop: boolean }) {
  if (!orders.length && !closed.length && !shop) return null;
  return (
    <Section title="Comenzi" right={orders.length ? <M minor={orders.reduce((s, o) => s + (o.price_minor || 0), 0)} round /> : undefined}>
      {!orders.length && <p className="empty">Nicio comandă deschisă. Spune „Andrei vrea 2 suporturi până vineri, 120 de lei”.</p>}
      <ul className="lines">{orders.map((o) => (
        <li className="line" key={o.id}>
          <span className="grow"><span className="t">{cap(o.label)}</span>
            <span className={`sub ${o.late ? "bad" : ""}`}>{[o.status === "gata" ? "gata, de dat" : o.when || "fără termen"].join(", ")}{o.price_minor ? <>, <M minor={o.price_minor} /></> : null}</span></span>
          {o.status === "gata" ? <button className="btn small primary" onClick={() => act("order_update", { id: o.id, status: "livrat" })}>Am dat-o</button>
            : <button className="btn small" onClick={() => act("order_update", { id: o.id, status: "gata" })}>E gata</button>}
        </li>
      ))}</ul>
      {closed.length > 0 && (
        <details className="fold flat"><summary>Încheiate</summary><ul className="lines">{closed.map((o) => (
          <li className="line" key={o.id}><span className="grow"><span className="t muted">{cap(o.label)}</span><span className="sub">{o.status}</span></span>{o.price_minor ? <span className="v muted"><M minor={o.price_minor} /></span> : null}</li>
        ))}</ul></details>
      )}
    </Section>
  );
}

export function Hours({ slug, work, running }: { slug: string; work: StudioData["work"]; running: { slug: string; minutes: number } | null }) {
  const on = running?.slug === slug;
  return (
    <Section title="Ore lucrate" right="luna asta">
      <div className="line"><span className="grow"><span className="t">{work ? span(work.minutes) : "Nicio oră notată"}</span>
        <span className="sub">{on ? `ceasul merge de ${span(running!.minutes)}` : work?.hour_minor != null ? <>îți iese ora la <M minor={work.hour_minor} round /></> : work ? "de la o oră în sus îți spun cât iese ora" : "ca să vezi cât îți iese ora"}</span></span>
        {on ? <button className="btn small primary" onClick={() => act("work_stop")}>Oprește</button>
          : <button className="btn small" onClick={() => act("work_start", { project: slug })}>Mă apuc</button>}</div>
    </Section>
  );
}

export function Workshop({ d }: { d: StudioData }) {
  return (
    <>
      <Section title="Filament">
        {!d.filament.length && <p className="empty">Spune „am luat o rolă de PETG negru cu 90 de lei” și țin eu socoteala gramelor.</p>}
        <ul className="lines">{d.filament.map((f, i) => (
          <li className="line" key={f.id ?? `t${i}`}>
            <span className={`spool ${f.color ? "" : "none"}`} style={f.color ? { background: f.color } : undefined} aria-hidden="true" />
            <span className="grow"><span className="t">{f.name}</span><span className={`sub ${f.low ? "warmtext" : ""}`}>{f.loaded ? "în imprimantă" : "pe raft"}{f.low ? ", pe terminate" : ""}</span></span>
            {f.pct !== null && <span className="meter" aria-hidden="true"><i className={f.low ? "low" : ""} style={{ width: `${Math.max(2, f.pct)}%` }} /></span>}
            <span className="v grams">{f.grams_left !== null ? `${f.grams_left} g` : f.pct !== null ? `${f.pct}%` : ""}</span>
          </li>
        ))}</ul>
      </Section>
      {d.prints.length > 0 && (
        <Section title="Printuri" right={d.print_month?.count ? `${count(d.print_month.count, "print", "printuri")} luna asta` : undefined}>
          <ul className="lines">{d.prints.map((p) => (
            <li className="line" key={p.id}><span className="grow"><span className="t clip">{p.job ? cap(p.job.replace(/_/g, " ")) : "Print fără nume"}</span>
              <span className="sub">{[relDay(p.ended.slice(0, 10)), p.minutes ? span(p.minutes) : "", p.grams ? `${p.grams} g` : "", p.order_what && `pentru ${p.order_what}`].filter(Boolean).join(", ")}</span></span>
              {p.result !== "gata" && <span className="v bad">{p.result}</span>}</li>
          ))}</ul>
        </Section>
      )}
    </>
  );
}
