import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { cap, relDay } from "../lib/fmt";
import { go, Page } from "../lib/nav";
import { openTalk } from "../lib/talk";
import { Icon } from "../components/Icon";
import { Empty, PageHead, Section } from "../components/ui";

type Hit = { title: string; sub: string; day: string | null; go: [Page, string | null] | null };
type Group = { title: string; hits: Hit[] };
let last = ""; // coming back from a result finds the same search

/** One box over everything Kairo keeps. */
export function Search() {
  const [q, setQ] = useState(last);
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [err, setErr] = useState("");
  const seq = useRef(0);
  useEffect(() => {
    last = q;
    const mine = ++seq.current;
    if (q.trim().length < 2) { setGroups(null); setErr(""); return; }
    const h = setTimeout(() => api.get<{ groups: Group[] }>(`/api/search?q=${encodeURIComponent(q.trim())}`)
      .then((r) => { if (mine === seq.current) { setGroups(r.groups); setErr(""); } })
      .catch((e) => { if (mine === seq.current) setErr(e.message); }), 200);
    return () => clearTimeout(h);
  }, [q]);
  return (
    <>
      <PageHead title="Caută" back={{ label: "Azi", go: () => go("azi") }} />
      <label className="search"><Icon name="search" size={18} />
        <input type="search" autoFocus placeholder="ulei, Andrei, filament" aria-label="Caută în tot" value={q} onChange={(e) => setQ(e.target.value)} /></label>
      {err && <p className="err" role="alert">{err}</p>}
      {!groups && !err && <Empty>Caută în planuri, bani, comenzi, liste, calendar, conversații și în ce ai făcut. Jurnalul intră și el, dacă e descuiat.</Empty>}
      {groups && !groups.length && <><Empty>Nimic cu „{q.trim()}”.</Empty><button className="btn" onClick={() => openTalk("text")}>Întreabă-l pe Kairo</button></>}
      <div aria-live="polite">{groups?.map((g) => (
        <Section key={g.title} title={g.title}>
          <ul className="lines">{g.hits.map((h, i) => {
            const inside = <><span className="grow"><span className="t clip">{cap(h.title)}</span>{h.sub && <span className="sub">{h.sub}</span>}</span>{h.day && <span className="muted">{relDay(h.day)}</span>}</>;
            return <li key={i}>{h.go ? <button className="line" onClick={() => go(h.go![0], h.go![1])}>{inside}</button> : <div className="line">{inside}</div>}</li>;
          })}</ul>
        </Section>
      ))}</div>
    </>
  );
}
