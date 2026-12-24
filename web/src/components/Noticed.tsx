import { act } from "../lib/api";
import { go, Page } from "../lib/nav";
import { Icon } from "./Icon";

type Button = { label: string; tool?: string; args?: Record<string, unknown>; go?: [Page, string | null] };
export type Card = { key: string; title: string; text: string; buttons: Button[] };
type Learned = { id: number; title: string; why: string };

/** What Kairo saw by himself today. Every line says one thing and carries the button that settles it. */
export function Noticed({ cards, learned }: { cards: Card[]; learned?: Learned }) {
  if (!cards.length && !learned) return null;
  const press = (b: Button) => (b.go ? go(b.go[0], b.go[1]) : act(b.tool!, b.args));
  return (
    <section className="learned" aria-label="Ce a observat Kairo">
      <p className="learned-k"><Icon name="spark" size={18} />Kairo a observat</p>
      <ul className="seen">
        {cards.map((c) => (
          <li key={c.key}>
            <div className="seen-head"><span className="grow"><b>{c.title}</b><span>{c.text}</span></span>
              <button className="icon-btn" aria-label={`Ascunde: ${c.title}`} onClick={() => act("noticed_hide", { key: c.key })}><Icon name="close" size={18} /></button></div>
            {c.buttons.length > 0 && <div className="chips">{c.buttons.map((b) => <button key={b.label} className="chip" onClick={() => press(b)}>{b.label}</button>)}</div>}
          </li>
        ))}
        {learned && (
          <li>
            <div className="seen-head"><span className="grow"><b>{learned.title}</b><span>Pare obicei: {learned.why}.</span></span></div>
            <div className="chips">
              <button className="chip" onClick={() => act("habits_update", { id: learned.id, strict: true })}>Ține-mă strict</button>
              <button className="chip" onClick={() => act("habits_update", { id: learned.id, strict: false })}>Doar întreabă-mă</button>
              <button className="chip" onClick={() => act("habits_forget", { id: learned.id })}>Nu e obicei</button>
            </div>
          </li>
        )}
      </ul>
    </section>
  );
}
