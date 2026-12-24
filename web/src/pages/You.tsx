import { FormEvent, useEffect, useState } from "react";
import { act, api, ToolResult } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { cap, count, dayLong, shortDate } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { Chart } from "../components/Chart";
import { Icon } from "../components/Icon";
import { Empty, PageHead, Section, Sheet, Toggle, Waiting } from "../components/ui";

/* Tu = what Kairo learned about you. Nothing to fill in here: it only shows, and lets you correct. */

type HDay = { day: string; state: null | "done" | "missed" | "skipped" | "open" | "cancelled" | "excused" };
type Habit = { id: number; title: string; repeat: string; repeat_text: string; at: string | null; until: string | null; mine: number;
  strict: number; origin: string; status: string; why: string; actions: string; days: HDay[] };
type Y = {
  habits: Habit[]; stats: { done: number; missed: number; postponed: number; rate: number; closed: number };
  patterns: string[]; tone: string; tokens_left: number; emergency_left: number;
  month: { done: number; missed: number; gym: number; journal_days: number; moments: number };
  weeks: { start: string; done: number; missed: number }[];
  body: { weights: { date: string; grams: number }[]; goal_kg: number | null; food: { kcal_mid: number; target: number; meals?: number } | null };
  dates: { id: number; title: string; date: string; days: number; turns: number | null; note: string }[];
  facts: { id: number; topic: string; text: string }[];
  away: null | { end_day: string };
};
const DAY_RO: Record<string, string> = { done: "făcut", missed: "ratat", skipped: "sărit", open: "urmează", cancelled: "anulat", excused: "scuzat" };

export function You() {
  const { data, error, reload } = useData<Y>("/api/you", ["tool", "plan"]);
  const [sel, setSel] = useState<number | null>(null);
  if (!data) return <Waiting error={error} retry={reload} title="Tu" />;
  const mine = data.habits.filter((h) => h.mine), kairo = data.habits.filter((h) => !h.mine);
  const w = data.body.weights, last = w[w.length - 1];
  const kg = (g: number) => `${(g / 1000).toFixed(1).replace(".", ",")} kg`;
  const most = Math.max(1, ...data.weeks.map((x) => x.done + x.missed));
  const picked = data.habits.find((h) => h.id === sel) || null;
  const m = data.month;

  return (
    <>
      <PageHead title="Tu" sub="Ce a înțeles Kairo din ce spui, scrii și faci. Aici doar corectezi.">
        <button className="icon-btn" aria-label="Setări" onClick={() => go("tu", "setari")}><Icon name="settings" /></button>
      </PageHead>

      <Section title="Obiceiuri" right={mine.length ? "ultimele 14 zile" : undefined}>
        {!mine.length && <Empty>Încă nimic. După câteva zile în care spui ce ai făcut, Kairo vede singur ce se repetă.</Empty>}
        <ul className="habits">{mine.map((h) => (
          <li key={h.id}><button onClick={() => setSel(h.id)} className={h.status === "pauză" ? "paused" : ""}>
            <span className="h-name">{h.title}</span>
            <span className="h-dots" role="img" aria-label={`Făcut de ${h.days.filter((d) => d.state === "done").length} ori în 14 zile`}>
              {h.days.map((d) => <i key={d.day} className={d.state || "none"} title={`${dayLong(d.day)}: ${d.state ? DAY_RO[d.state] : "nu era cazul"}`} />)}</span>
            <span className="h-sub">{h.repeat_text}{h.at ? `, la ${h.at}` : ""}. {h.status === "pauză" ? "În pauză." : h.strict ? "Te țin strict." : "Doar te întreb."}</span>
          </button></li>
        ))}</ul>
        {kairo.length > 0 && <>
          <h3 className="sub-h">Ce face Kairo singur</h3>
          <ul className="lines">{kairo.map((h) => (
            <li key={h.id}><button className="line" onClick={() => setSel(h.id)}><span className="grow"><span className="t">{h.title}</span>
              <span className="sub">{h.repeat_text}{h.at ? `, la ${h.at}` : ""}{h.actions ? `. ${h.actions}` : ""}{h.status === "pauză" ? " (în pauză)" : ""}</span></span><Icon name="chevron" size={16} /></button></li>
          ))}</ul>
        </>}
      </Section>

      <Section title="Cum îți merge" right="pe săptămâni">
        <div className="weeks" role="img" aria-label={data.weeks.map((x) => `săptămâna din ${shortDate(x.start)}: ${x.done} făcute, ${x.missed} ratate`).join("; ")}>
          {data.weeks.map((x, i) => (
            <div className="wk" key={x.start} title={`Din ${shortDate(x.start)}: ${x.done} făcute, ${x.missed} ratate`}>
              <b>{x.done || ""}</b>
              {x.missed > 0 && <i className="miss" style={{ height: `${(74 * x.missed) / most}%` }} />}
              <i className="ok" style={{ height: `${(74 * x.done) / most}%` }} />
              <span>{i === data.weeks.length - 1 ? "acum" : shortDate(x.start).split(" ").slice(0, 2).join(" ")}</span>
            </div>
          ))}
        </div>
        {data.weeks.some((x) => x.missed) && <p className="legend"><i className="ok" />făcute<i className="miss" />ratate</p>}
        <p className="prose">Luna asta: {[m.moments > 0 && count(m.moments, "lucru făcut", "lucruri făcute"), m.gym > 0 && `sală ${m.gym === 1 ? "o dată" : `de ${m.gym} ori`}`, m.journal_days > 0 && `jurnal în ${count(m.journal_days, "zi", "zile")}`,
          m.missed > 0 && count(m.missed, "plan ratat", "planuri ratate")].filter(Boolean).join(", ") || "încă nimic"}.
          {data.stats.closed > 0 && ` Săptămâna asta ai ținut ${data.stats.done} din ${data.stats.closed} planuri.`}</p>
        {data.patterns.map((p) => <p className="note" key={p}>{cap(p)}.</p>)}
      </Section>

      <Section title="Zile importante">
        {!data.dates.length && <Empty>Spune „ziua lui Andrei e pe 22 decembrie” și te anunț din timp, în fiecare an.</Empty>}
        <ul className="lines">{data.dates.map((d) => (
          <li className="line" key={d.id}><span className="grow"><span className="t">{d.title}{d.turns ? `, ${d.turns} ani` : ""}</span><span className="sub">{cap(dayLong(d.date))}{d.note && `. ${d.note}`}</span></span>
            <span className={`v ${d.days <= 7 ? "warmtext" : "muted"}`}>{d.days === 0 ? "azi" : d.days === 1 ? "mâine" : count(d.days, "zi", "zile")}</span>
            <button className="icon-btn" aria-label={`Uită: ${d.title}`} onClick={() => act("dates_remove", { id: d.id })}><Icon name="close" size={16} /></button></li>
        ))}</ul>
      </Section>

      <Section title="Corp">
        {last ? (w.length > 1
          ? <Chart label={data.body.goal_kg ? `Greutate, ținta e ${data.body.goal_kg} kg` : "Greutate"} height={96} points={w.map((x) => ({ date: x.date, v: x.grams }))} value={kg} />
          : <p className="prose">{kg(last.grams)} pe {shortDate(last.date)}. De la a doua cântărire apare și graficul.</p>)
          : <Empty>Spune „cântăresc 73” și apare aici.</Empty>}
        {data.body.food && <ul className="lines"><li className="line"><span className="grow">Mâncare azi</span><span className="v">{data.body.food.kcal_mid} din {data.body.food.target} kcal</span></li></ul>}
      </Section>

      <Section title="Ce știe despre tine">
        {!data.facts.length && <Empty>Kairo ține minte singur lucrurile care nu se schimbă: preferințe, oameni, decizii.</Empty>}
        <ul className="facts-list">{data.facts.map((f) => (
          <li key={f.id}><span>{f.text}</span><button className="icon-btn" aria-label={`Uită: ${f.text}`} onClick={() => act("memory_forget", { id: f.id })}><Icon name="close" size={16} /></button></li>))}</ul>
      </Section>

      <Section title="Mai mult">
        <ul className="lines">
          <li><button className="line" onClick={() => go("tu", "cifre")}><Icon name="chart" /><span className="grow"><span className="t">Luna și anul în cifre</span><span className="sub">bani, ore, sală, ce ai făcut</span></span><Icon name="chevron" size={16} /></button></li>
          <li><button className="line" onClick={() => go("tu", "casa")}><Icon name="home" /><span className="grow"><span className="t">Casă</span><span className="sub">lumini, muzică, aer, reguli</span></span><Icon name="chevron" size={16} /></button></li>
          <li><button className="line" onClick={() => (data.away ? act("plans_away_end") : openTalk("text"))}><Icon name="sun" /><span className="grow"><span className="t">{data.away ? `Plecat până pe ${data.away.end_day}` : "Plec câteva zile"}</span><span className="sub">{data.away ? "apasă ca să revii de azi" : "spune-i cât lipsești; zilele nu se pun ca ratate"}</span></span><Icon name="chevron" size={16} /></button></li>
          <li><button className="line" onClick={() => go("tu", "setari")}><Icon name="settings" /><span className="grow"><span className="t">Setări</span><span className="sub">cât insistă, ore, voce, aspect</span></span><Icon name="chevron" size={16} /></button></li>
        </ul>
        <Built />
      </Section>

      {picked && <HabitSheet key={picked.id} h={picked} onClose={() => setSel(null)} />}
    </>
  );
}

function HabitSheet({ h, onClose }: { h: Habit; onClose: () => void }) {
  const [at, setAt] = useState(h.at || "");
  const [sure, setSure] = useState(false);
  const run = async (name: string, args: Record<string, unknown>) => { const r = await act(name, args); if (r.ok) onClose(); };
  const save = (e: FormEvent) => { e.preventDefault(); run("habits_update", { id: h.id, at: at || "oricând" }); };
  return (
    <Sheet open onClose={onClose} title={h.title}>
      <p className="sheet-sub">{cap(h.repeat_text)}{h.actions ? `. Kairo: ${h.actions}` : ""}.{h.why ? ` Am observat: ${h.why}.` : ""}</p>
      {h.mine === 1 && <div className="line"><span className="grow"><span className="t">Ține-mă strict</span><span className="sub">{h.strict ? "insistă până îl faci sau îl muți" : "doar te întreabă dacă l-ai făcut"}</span></span>
        <Toggle label="Ține-mă strict" on={!!h.strict} onChange={(v) => act("habits_update", { id: h.id, strict: v })} /></div>}
      <form className="pick" onSubmit={save}>
        <input className="input" type="time" aria-label="Ora" value={at} onChange={(e) => setAt(e.target.value)} />
        {h.mine === 1 && at && <button type="button" className="btn quiet" onClick={() => setAt("")}>Fără oră</button>}
        <button className="btn" disabled={at === (h.at || "")}>Schimbă ora</button>
      </form>
      <p className="hint">Zilele le schimbi spunând, de exemplu „sala e luni, miercuri și vineri”.</p>
      <button className="btn wide" onClick={() => run("habits_update", { id: h.id, status: h.status === "pauză" ? "activ" : "pauză" })}>{h.status === "pauză" ? "Reia" : "Pune în pauză"}</button>
      <button className="btn quiet wide danger-text" onClick={() => (sure ? run("habits_forget", { id: h.id }) : setSure(true))}>{sure ? "Sigur? Nu-l mai propun" : h.origin === "învățat" ? "Nu e obicei, uită-l" : "Șterge obiceiul"}</button>
    </Sheet>
  );
}

type HubProj = { slug: string; name: string; status: string; running?: boolean; last_summary?: string };
function Built() {
  const [list, setList] = useState<HubProj[]>([]);
  useEffect(() => { api.tool<ToolResult & { projects?: HubProj[] }>("project_list").then((r) => setList(r.projects || [])).catch(() => {}); }, []);
  if (!list.length) return null;
  return (
    <>
      <h3 className="sub-h">Construite de Kairo</h3>
      <ul className="lines">{list.map((p) => (
        <li key={p.slug} className="line"><span className="grow"><span className="t">{p.name}</span>{p.last_summary && <span className="sub">{p.last_summary}</span>}</span><span className="v muted">{p.running ? "lucrez" : p.status}</span></li>
      ))}</ul>
    </>
  );
}
