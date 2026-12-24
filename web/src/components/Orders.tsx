import { act } from "../lib/api";
import { cap } from "../lib/fmt";
import { Money as M, Section } from "./ui";

export type Order = { id: number; label: string; price_minor: number | null; when: string; late: boolean; status: string; platform: string };
export type StudioData = { orders: Order[]; closed: Order[] };

export function Orders({ orders, closed }: { orders: Order[]; closed: Order[] }) {
  if (!orders.length && !closed.length) return null;
  return (
    <Section title="Comenzi" right={orders.length ? <M minor={orders.reduce((s, o) => s + (o.price_minor || 0), 0)} round /> : undefined}>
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
