import { FormEvent, useState } from "react";
import { act } from "../lib/api";
import { useData } from "../lib/live";
import { cap } from "../lib/fmt";
import { go } from "../lib/nav";
import { Icon } from "../components/Icon";
import { PageHead, Section, Waiting } from "../components/ui";

type L = { name: string; left: number; items: { id: number; text: string; done: boolean }[] };
const FIRST = "cumpărături";

/** Lists he fills by talking. Here he ticks things off in the shop, one thumb, big targets. */
export function Lists() {
  const { data, error, reload } = useData<{ lists: L[] }>("/api/lists", ["tool"]);
  const back = { label: "Azi", go: () => go("azi") };
  if (!data) return <><PageHead title="Liste" back={back} /><Waiting error={error} retry={reload} /></>;
  const lists = data.lists.some((l) => l.name === FIRST) ? data.lists : [{ name: FIRST, left: 0, items: [] }, ...data.lists];
  return (
    <>
      <PageHead title="Liste" back={back} sub="Spune „pune lapte și ouă pe listă”. O listă nouă apare singură când îi spui un nume, ca „pune Dune pe lista de filme”." />
      {lists.map((l) => (
        <Section key={l.name} title={cap(l.name)} right={l.left > 0 ? l.left : undefined}>
          <ul className="plans">{l.items.map((i) => (
            <li key={i.id} className={`plan ${i.done ? "done" : ""}`}>
              <label className="plan-body"><span className="what"><span className="t">{i.text}</span></span></label>
              <button className={`check ${i.done ? "done" : ""}`} aria-label={i.done ? `Pune înapoi: ${i.text}` : `Bifează: ${i.text}`} aria-pressed={i.done}
                onClick={() => act("list_check", { id: i.id, done: !i.done })}><Icon name="check" size={18} /></button>
            </li>
          ))}</ul>
          <Add list={l.name} />
        </Section>
      ))}
    </>
  );
}

function Add({ list }: { list: string }) {
  const [t, setT] = useState("");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (t.trim() && (await act("list_add", { items: t.trim(), list })).ok) setT("");
  };
  return (
    <form className="pick list-add" onSubmit={save}>
      <input className="input" placeholder="Adaugă, cu virgulă între ele" aria-label={`Adaugă pe lista de ${list}`} value={t} onChange={(e) => setT(e.target.value)} enterKeyHint="done" />
      <button className="btn" disabled={!t.trim()}>Pune</button>
    </form>
  );
}
