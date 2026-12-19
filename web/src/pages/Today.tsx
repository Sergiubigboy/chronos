import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { longDate, STATE_RO } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { toast } from "../lib/toast";
import { DayRail } from "../components/DayRail";
import { Icon } from "../components/Icon";
import { Label, Money, Sheet } from "../components/ui";

export type Plan = {
  id: number; title: string; day: string; at: string | null; until: string | null; mine: number; strict: number; importance: number;
  habit_id: number | null; state: string; postponed_count: number; origin: string; actions: string; time: string | null; until_time: string | null;
};
type T = {
  name: string; next: Plan | null; tokens_left: number; tone: string;
  day: { items: Plan[]; did: { title: string; time: string | null; source: string }[]; sunrise: string; sunset: string };
  tomorrow: Plan[]; learned: { id: number; title: string; why: string }[];
  money: { today_out: number; today_in: number; month_out: number; month_in: number; total: number; goal: { pct: number; have_eur_minor: number } };
  food: { kcal_mid: number; target: number; pct: number; meals: number };
  bus: null | { dest?: string; message?: string; error?: string };
  away: null | { end_day: string };
};
const OPEN = ["planned", "active", "postponed"];

function Clock() {
  const [d, setD] = useState(new Date());
  useEffect(() => { const h = setInterval(() => setD(new Date()), 1000); return () => clearInterval(h); }, []);
  return (
    <>
      <div className="clock">{String(d.getHours()).padStart(2, "0")}:{String(d.getMinutes()).padStart(2, "0")}
        <span className="sec">{String(d.getSeconds()).padStart(2, "0")}</span></div>
      <div className="datebar"><span>{longDate(d)}</span></div>
    </>
  );
}

export async function act(name: string, args: Record<string, unknown>) {
  const r = await api.tool(name, args);
  toast(r.message);
  return r;
}

function kind(p: Plan) {
  if (!p.mine) return "Kairo face singur";
  const who = p.origin === "obicei" ? (p.strict ? "obicei · te țin de el" : "obicei · doar te întreb") : p.origin === "jurnal" ? "din jurnal" : "ai zis";
  return who + (p.until_time && p.time ? ` · până la ${p.until_time}` : "") + (p.postponed_count ? ` · amânat ${p.postponed_count}×` : "");
}

export function PlanRow({ p, onOpen }: { p: Plan; onOpen: (p: Plan) => void }) {
  const open = OPEN.includes(p.state);
  return (
    <div className={`row plan ${p.state === "active" ? "now" : ""} ${!open ? "closed" : ""}`}>
      <span className="meta when">{p.time || "—"}</span>
      {p.mine ? (
        <button className={`check ${p.state === "done" ? "on" : ""} ${p.state === "active" ? "active" : ""}`} aria-label={`Făcut: ${p.title}`}
          disabled={!open} onClick={() => act("plans_done", { id: p.id })}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3"><path d="M5 12.5l4 4L19 7" /></svg>
        </button>
      ) : <span className="kairo-dot" aria-label="Kairo"><Icon name="spark" size={16} /></span>}
      <button className="grow plan-body" onClick={() => onOpen(p)}>
        <div className="t">{p.title}</div>
        <div className="sub">{p.mine ? kind(p) : p.actions || "Kairo face singur"}</div>
      </button>
      {!open && p.state !== "done" && <span className={`state ${p.state}`}>{STATE_RO[p.state] || p.state}</span>}
      {p.state === "active" && <span className="state active">acum</span>}
    </div>
  );
}

export function PlanSheet({ p, tokens, onClose }: { p: Plan | null; tokens: number; onClose: () => void }) {
  const go2 = async (name: string, args: Record<string, unknown>) => { const r = await act(name, args); if (r.ok) onClose(); };
  return (
    <Sheet open={!!p} onClose={onClose} title={p ? (p.time ? `${p.time} · ${p.title}` : p.title) : ""}>
      {p && (
        <div className="stack">
          <p className="muted" style={{ margin: "0 0 8px" }}>{p.mine ? kind(p) : `Kairo face singur: ${p.actions}`}</p>
          {p.mine && OPEN.includes(p.state) && <>
            <button className="btn primary" onClick={() => go2("plans_done", { id: p.id })}><Icon name="check" size={18} />Făcut</button>
            {tokens > 0 && <div className="grid-btn">
              <button className="btn" onClick={() => go2("plans_postpone", { id: p.id, until: "+30m" })}>Peste 30 min</button>
              <button className="btn" onClick={() => go2("plans_postpone", { id: p.id, until: "mâine" })}>Pe mâine</button>
            </div>}
            <p className="faint" style={{ fontSize: 13, margin: "2px 0" }}>{tokens > 0 ? `Mai ai ${tokens} ${tokens === 1 ? "amânare" : "amânări"} azi.` : "Nu mai ai amânări azi."} Pentru altă oră, spune-i: „mută-l la 18”.</p>
            <button className="btn ghost" onClick={() => go2("plans_cancel", { id: p.id, reason: "nu azi" })}>Nu azi</button>
          </>}
          {p.habit_id && (
            <button className="btn ghost" onClick={() => go2("habits_update", { id: p.habit_id, strict: !p.strict })}>
              {p.strict ? "Fă-l blând (doar să mă întrebe)" : "Ține-mă strict de el"}
            </button>
          )}
          {!p.mine && <button className="btn" onClick={() => go2("plans_run_actions", { id: p.id })}>Rulează acum</button>}
        </div>
      )}
    </Sheet>
  );
}

export function Today() {
  const { data } = useData<T>("/api/today", ["tool", "plan", "chat", "notify"]);
  const [sel, setSel] = useState<Plan | null>(null);
  if (!data) return null;
  const items = data.day.items;
  const timed = items.filter((p) => p.time);
  const flex = items.filter((p) => !p.time);
  const marks = timed.map((p) => ({ at: p.time!, kind: (p.mine ? "commitment" : "routine") as "commitment" | "routine", state: p.state, title: p.title }));
  const n = data.next;
  const left = items.filter((p) => p.mine && OPEN.includes(p.state)).length;
  const doneN = items.filter((p) => p.mine && p.state === "done").length;

  return (
    <>
      <div className="topbar">
        <h1>{data.name}</h1>
        <span className="pill">{left ? `${left} de făcut · ${doneN} făcute` : doneN ? `${doneN} făcute azi` : ""}</span>
      </div>

      <section className="section">
        <Clock />
        <DayRail marks={marks} />
      </section>

      {data.away && <div className="otd">Ești în modul plecat până pe {data.away.end_day}. Nu te bat la cap.</div>}

      {n ? (
        <section className="section">
          <div className="next">
            <div>
              <div className="when">{n.state === "active" ? "ACUM" : n.time ? `URMEAZĂ · ${n.time}` : "AZI, ORICÂND"}</div>
              <div className="what">{n.title}</div>
            </div>
            <button className="btn primary" onClick={() => act("plans_done", { id: n.id })}>Făcut</button>
          </div>
        </section>
      ) : (
        <section className="section">
          <div className="next empty-next">
            <div>
              <div className="when">ZIUA E LIBERĂ</div>
              <div className="what">Spune-i ce vrei să faci. Ora e opțională.</div>
            </div>
            <button className="btn primary" onClick={() => openTalk()}><Icon name="mic" size={18} />Vorbește</button>
          </div>
        </section>
      )}

      <section className="section">
        <Label idx="01" right={data.tokens_left ? `${data.tokens_left} amânări` : "fără amânări"}>Azi</Label>
        <div className="rows">
          {timed.map((p) => <PlanRow key={p.id} p={p} onOpen={setSel} />)}
          {!timed.length && !flex.length && <div className="empty">Nimic pe azi. „Mâine vreau să…” e tot ce trebuie să spui.</div>}
        </div>
        {flex.length > 0 && <>
          <div className="sublabel">Oricând azi</div>
          <div className="rows">{flex.map((p) => <PlanRow key={p.id} p={p} onOpen={setSel} />)}</div>
        </>}
      </section>

      {data.learned.slice(0, 1).map((h) => (
        <section className="section" key={h.id}>
          <div className="learned">
            <div className="k"><Icon name="spark" size={16} />Kairo a observat</div>
            <div className="what">{h.title}</div>
            <div className="muted" style={{ fontSize: 14 }}>{h.why}. Te întreb doar dacă l-ai făcut.</div>
            <div className="chips mt">
              <button className="chip" onClick={() => act("habits_update", { id: h.id, strict: true })}>Ține-mă strict</button>
              <button className="chip" onClick={() => act("habits_update", { id: h.id, strict: false })}>Doar întreabă-mă</button>
              <button className="chip" onClick={() => act("habits_forget", { id: h.id })}>Nu e obicei</button>
            </div>
          </div>
        </section>
      ))}

      {data.day.did.length > 0 && (
        <section className="section">
          <Label idx="02">Ai mai făcut</Label>
          <div className="did">{data.day.did.map((d, i) => <span key={i} className="did-chip">{d.time && <b>{d.time}</b>}{d.title}</span>)}</div>
        </section>
      )}

      {data.tomorrow.length > 0 && (
        <section className="section">
          <Label idx="03">Mâine</Label>
          <div className="rows">
            {data.tomorrow.map((p) => (
              <div className="row" key={p.id}>
                <span className="meta when faint">{p.time || "—"}</span>
                <div className="grow"><div className="t">{p.title}</div></div>
                {!p.mine && <span className="faint"><Icon name="spark" size={14} /></span>}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="section">
        <Label idx="04" right={<button className="link" onClick={() => go("bani")}>Bani →</button>}>Bani și corp</Label>
        <div className="grid-2">
          <div className="stat"><div className="k">Azi</div><div className="v"><Money minor={-data.money.today_out} /></div>
            <div className="d">intrat <Money minor={data.money.today_in} /></div></div>
          <div className="stat"><div className="k">Mâncare</div><div className="v num">{data.food.kcal_mid}<span className="unit-s"> kcal</span></div>
            <div className="d">din {data.food.target} · {data.food.meals} {data.food.meals === 1 ? "masă" : "mese"}</div></div>
        </div>
        <div className="goal mt"><span>Spre 30.000 €</span><span className="num">{data.money.goal.pct}%</span></div>
        <div className="bar signal"><i style={{ width: `${Math.min(100, data.money.goal.pct)}%` }} /></div>
        {data.bus?.message && <div className="row mt"><Icon name="bus" /><div className="grow sub" style={{ fontSize: 14, color: "var(--muted)" }}>{data.bus.message}</div></div>}
      </section>

      <PlanSheet p={sel} tokens={data.tokens_left} onClose={() => setSel(null)} />
    </>
  );
}
