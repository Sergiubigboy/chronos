import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { shortDate } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { Spark } from "../components/Spark";
import { Empty, Label, Sheet, Toggle } from "../components/ui";

/* Tu = what Kairo learned about you. Nothing to fill in here: it only shows, and lets you correct. */

type Habit = { id: number; title: string; repeat: string; repeat_text: string; at: string | null; until: string | null; mine: number;
  strict: number; origin: string; status: string; why: string; actions: string; lead_min: number };
type Y = {
  habits: Habit[]; stats: { done: number; missed: number; skipped: number; postponed: number; rate: number; closed: number };
  patterns: string[]; tone: string; tokens_left: number; emergency_left: number;
  month: { done: number; missed: number; gym: number; journal_days: number; moments: number };
  weeks: { start: string; done: number; missed: number }[];
  body: { weights: { date: string; grams: number }[]; gym: { date: string }[]; goal_kg: number | null; food: { kcal_mid: number; target: number } };
  facts: { id: number; topic: string; text: string }[];
  away: null | { end_day: string };
};
const TONE: Record<string, string> = { gentle: "blând", normal: "normal", firm: "ferm" };

async function act(name: string, args: Record<string, unknown>) {
  const r = await api.tool(name, args);
  toast(r.message);
  return r;
}

export function You() {
  const { data } = useData<Y>("/api/you", ["tool", "plan"]);
  const [sel, setSel] = useState<Habit | null>(null);
  if (!data) return null;
  const mine = data.habits.filter((h) => h.mine);
  const kairo = data.habits.filter((h) => !h.mine);
  const w = data.body.weights;
  const lastW = w[w.length - 1];
  const maxWeek = Math.max(1, ...data.weeks.map((x) => x.done + x.missed));

  return (
    <>
      <div className="topbar"><h1>Tu</h1>
        <div className="actions"><button className="btn icon ghost" aria-label="Setări" onClick={() => go("tu", "setari")}><Icon name="settings" /></button></div>
      </div>
      <p className="lede">Ce a învățat Kairo din ce spui, scrii și faci. Nu completezi nimic aici, doar corectezi.</p>

      <section className="section">
        <Label idx="01" right={<span>ton {TONE[data.tone] || data.tone}</span>}>Obiceiurile tale</Label>
        <div className="rows">
          {mine.map((h) => (
            <div className="row" key={h.id}>
              <span className="meta when">{h.at || "—"}</span>
              <button className="grow plan-body" onClick={() => setSel(h)}>
                <div className="t">{h.title}{h.status === "pauză" && <span className="faint"> · pauză</span>}</div>
                <div className="sub">{h.repeat_text} · {h.origin === "învățat" ? "învățat de Kairo" : "ai zis tu"}</div>
              </button>
              <span className="faint mono" style={{ fontSize: 11 }}>{h.strict ? "STRICT" : "BLÂND"}</span>
              <Toggle label={`Ține-mă strict: ${h.title}`} on={!!h.strict} onChange={(v) => act("habits_update", { id: h.id, strict: v })} />
            </div>
          ))}
          {!mine.length && <Empty>Încă nimic. După câteva zile în care spui ce ai făcut („am fost la sală”), Kairo vede singur ce se repetă.</Empty>}
        </div>
        {kairo.length > 0 && <>
          <div className="sublabel">Ce face Kairo singur</div>
          <div className="rows">{kairo.map((h) => (
            <button className="row button" key={h.id} onClick={() => setSel(h)}>
              <span className="meta when">{h.at || "—"}</span>
              <div className="grow"><div className="t">{h.title}</div><div className="sub">{h.repeat_text} · {h.actions}</div></div>
              <Icon name="spark" size={16} />
            </button>
          ))}</div>
        </>}
      </section>

      <section className="section">
        <Label idx="02" right={<span>ultimele 8 săptămâni</span>}>Cum îți merge</Label>
        <div className="legend"><span><i className="ok" />lucruri făcute</span><span><i className="miss" />ratate</span></div>
        <div className="weeks" role="img" aria-label="Lucruri făcute și planuri ratate pe săptămâni">
          {data.weeks.map((x) => (
            <div className="wk" key={x.start} title={`săpt. ${shortDate(x.start)}: ${x.done} lucruri făcute, ${x.missed} ratate`}>
              <div className="col">
                <i className="miss" style={{ height: `${(100 * x.missed) / maxWeek}%` }} />
                <i className="ok" style={{ height: `${(100 * x.done) / maxWeek}%` }} />
              </div>
              <span>{shortDate(x.start).split(" ")[0]}</span>
            </div>
          ))}
        </div>
        <div className="grid-2 mt">
          <div className="stat"><div className="k">Luna asta</div><div className="v">{data.month.done}</div><div className="d">făcute · {data.month.missed} ratate</div></div>
          <div className="stat"><div className="k">Săptămâna</div><div className="v">{data.stats.rate}%</div><div className="d">{data.stats.postponed} amânări · {data.tokens_left} jetoane azi</div></div>
          <div className="stat"><div className="k">Sală</div><div className="v">{data.month.gym}</div><div className="d">ori luna asta</div></div>
          <div className="stat"><div className="k">Jurnal</div><div className="v">{data.month.journal_days}</div><div className="d">zile scrise luna asta</div></div>
        </div>
        {data.patterns.length > 0 && <div className="otd">{data.patterns.map((p) => <div key={p}>{p[0].toUpperCase() + p.slice(1)}.</div>)}</div>}
      </section>

      <section className="section">
        <Label idx="03">Corp</Label>
        {lastW ? (
          <>
            <div className="between"><div className="big-num">{(lastW.grams / 1000).toFixed(1)}<span className="unit-s"> kg</span></div>
              <span className="faint mono" style={{ fontSize: 12 }}>{shortDate(lastW.date)}{data.body.goal_kg ? ` · țintă ${data.body.goal_kg} kg` : ""}</span></div>
            <Spark values={w.map((x) => x.grams)} height={48} />
          </>
        ) : <Empty>Spune „cântăresc 73” și apare aici.</Empty>}
        <div className="row"><div className="grow">Mâncare azi</div><span className="meta">{data.body.food.kcal_mid} / {data.body.food.target} kcal</span></div>
      </section>

      <section className="section">
        <Label idx="04">Ce știe Kairo despre tine</Label>
        <div className="rows">
          {data.facts.map((f) => <div className="row" key={f.id}><span className="meta faint fact-topic">{f.topic}</span><div className="grow fact">{f.text}</div></div>)}
          {!data.facts.length && <Empty>Kairo ține minte singur lucrurile stabile: preferințe, oameni, decizii.</Empty>}
        </div>
      </section>

      <section className="section">
        <Label idx="05">Restul</Label>
        <div className="rows">
          <button className="row button" onClick={() => go("tu", "casa")}><Icon name="home" /><div className="grow">Casă<div className="sub">lumini, muzică, aer, vreme</div></div><span className="faint">›</span></button>
          <button className="row button" onClick={() => data.away ? act("plans_away_end", {}) : openTalk("text")}>
            <Icon name="sun" /><div className="grow">{data.away ? `Plecat până pe ${data.away.end_day}` : "Plec câteva zile"}<div className="sub">{data.away ? "apasă ca să revii de azi" : "spune-i cât lipsești; nu contează ca eșec"}</div></div><span className="faint">›</span></button>
          <button className="row button" onClick={() => go("tu", "setari")}><Icon name="settings" /><div className="grow">Setări<div className="sub">cât insistă, ore, voce, costuri</div></div><span className="faint">›</span></button>
        </div>
        <HubProjects />
      </section>

      <HabitSheet h={sel} onClose={() => setSel(null)} />
    </>
  );
}

function HabitSheet({ h, onClose }: { h: Habit | null; onClose: () => void }) {
  const run = async (name: string, args: Record<string, unknown>) => { const r = await act(name, args); if (r.ok) onClose(); };
  return (
    <Sheet open={!!h} onClose={onClose} title={h?.title || ""}>
      {h && (
        <div className="stack">
          <p className="muted" style={{ margin: 0 }}>{h.repeat_text}{h.at ? `, la ${h.at}` : ", oricând"}{h.actions ? ` · Kairo: ${h.actions}` : ""}</p>
          {h.why && <p className="faint" style={{ margin: "0 0 8px", fontSize: 13.5 }}>Am observat: {h.why}.</p>}
          {h.mine ? (
            <button className="btn" onClick={() => run("habits_update", { id: h.id, strict: !h.strict })}>{h.strict ? "Fă-l blând (doar să mă întrebe)" : "Ține-mă strict de el"}</button>
          ) : null}
          <button className="btn" onClick={() => run("habits_update", { id: h.id, status: h.status === "pauză" ? "activ" : "pauză" })}>{h.status === "pauză" ? "Reia" : "Pune pe pauză"}</button>
          <button className="btn ghost" onClick={() => run("habits_forget", { id: h.id })}>{h.origin === "învățat" ? "Nu e obicei, uită-l" : "Șterge"}</button>
          <p className="faint" style={{ fontSize: 13, margin: 0 }}>Ora sau zilele le schimbi spunând, de ex. „sala e la 19 de acum”.</p>
        </div>
      )}
    </Sheet>
  );
}

type HubProj = { slug: string; name: string; status: string; running?: boolean; last_summary?: string };
function HubProjects() {
  const [list, setList] = useState<HubProj[] | null>(null);
  useEffect(() => { api.tool<{ ok: boolean; message: string; projects: HubProj[] }>("project_list").then((r) => setList(r.projects || [])).catch(() => setList([])); }, []);
  if (!list?.length) return null;
  return (
    <>
      <div className="sublabel">Construite pe Pi</div>
      <div className="rows">{list.map((p) => (
        <div key={p.slug} className="row"><div className="grow"><div className="t">{p.name}</div>
          {p.last_summary && <div className="sub t">{p.last_summary}</div>}</div><span className="pill">{p.running ? "lucrez" : p.status}</span></div>
      ))}</div>
    </>
  );
}
