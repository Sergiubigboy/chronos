import { useEffect, useState } from "react";
import { act } from "../lib/api";
import { useData } from "../lib/live";
import { go } from "../lib/nav";
import { awayFrom, cap, count, longDate } from "../lib/fmt";
import { openTalk } from "../lib/talk";
import { setSun } from "../lib/theme";
import { useMinute } from "../lib/now";
import { DayArc } from "../components/DayArc";
import { Icon } from "../components/Icon";
import { Card, Noticed } from "../components/Noticed";
import { about, finish, isOpen, Plan, PlanRow, PlanSheet } from "../components/Plan";
import { Money, Section, Waiting } from "../components/ui";

type T = {
  name: string; next: Plan | null; tokens_left: number; emergency_left: number;
  day: { items: Plan[]; did: { title: string; time: string | null; source: string }[]; sunrise: string; sunset: string;
    events: { title: string; time: string | null; end_time: string | null; place: string }[] };
  tomorrow: Plan[]; learned: { id: number; title: string; why: string }[];
  money: { today_out: number; today_in: number; month_out: number; month_in: number; goal: { pct: number } };
  food: { kcal_mid: number; target: number; meals: number } | null;
  bus: null | { message?: string };
  printer: null | { active: boolean; online: boolean; job: string; line: string; percent?: number };
  noticed: Card[]; lists: { name: string; left: number }[]; work: null | { project: string; minutes: number };
  away: null | { end_day: string };
};
const span = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`);
type Weather = { temp: number | null; desc: string | null; max: number | null; min: number | null; rain_pct: number | null };

export function Today() {
  const { data, error, reload } = useData<T>("/api/today", ["tool", "plan", "notify", "printer"]);
  const { data: sky } = useData<Weather>("/api/weather", []);
  const [sel, setSel] = useState<number | null>(null);
  const now = useMinute();
  useEffect(() => { reload(); }, [now, reload]); // buses and "next" move with the clock, not only with events
  const up = data?.day.sunrise, down = data?.day.sunset;
  useEffect(() => { if (up && down) setSun(up, down); }, [up, down]);
  if (!data) return <Waiting error={error} retry={reload} title={cap(longDate(now))} />;

  const items = data.day.items, n = data.next;
  const also = items.filter((p) => p.state === "active" && p.id !== n?.id);
  const later = items.filter((p) => isOpen(p) && p.state !== "active" && p.time && p.id !== n?.id);
  const anytime = items.filter((p) => isOpen(p) && p.state !== "active" && !p.time && p.id !== n?.id);
  const closed = items.filter((p) => !isOpen(p));
  const mine = items.filter((p) => p.mine);
  const left = mine.filter(isOpen).length, done = mine.filter((p) => p.state === "done").length;
  const picked = [...items, ...data.tomorrow].find((p) => p.id === sel) || null;
  const summary = [left && `${left} de făcut`, done && `${done} ${done === 1 ? "făcut" : "făcute"}`].filter(Boolean).join(", ");
  const hhmm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const doneCount = closed.length + data.day.did.length;

  return (
    <div className="today">
      <header className="page-head day-head">
        <div className="page-title"><h1>{cap(longDate(now))}</h1>
          <div className="actions"><button className="icon-btn" aria-label="Caută în tot" onClick={() => go("azi", "cauta")}><Icon name="search" /></button></div></div>
        <p className="lede">{[sky?.temp != null && `${sky.temp}°, ${sky.desc}`, sky?.rain_pct != null && sky.rain_pct >= 40 && `${sky.rain_pct}% ploaie`, summary || "nimic promis"].filter(Boolean).join(" · ")}</p>
      </header>

      <DayArc items={items} sunrise={data.day.sunrise} sunset={data.day.sunset} now={now} onPick={(p) => setSel(p.id)} />

      {data.away && <p className="note">Ești plecat până pe {data.away.end_day}. Nu te bat la cap.</p>}

      {n ? (
        <section className={`next ${n.state}`}>
          <button className="next-text" onClick={() => setSel(n.id)}>
            <span className="next-when">{n.state === "active" ? (n.time ? `Acum, ${awayFrom(n.time, now)}` : "Acum") : n.time ? `La ${n.time}, ${awayFrom(n.time, now)}` : "Azi, oricând"}</span>
            <span className="next-what">{n.title}</span>
            <span className="next-sub">{about(n)}</span>
          </button>
          <div className="next-do">
            <button className="btn primary" onClick={() => finish(n)}><Icon name="check" size={20} />Făcut</button>
            <button className="btn" onClick={() => setSel(n.id)}>Mută</button>
          </div>
        </section>
      ) : (
        <section className="next free">
          <div className="next-text"><span className="next-what">{done ? "Ai terminat pe azi." : "Ziua e liberă."}</span>
            <span className="next-sub">Spune-i ce vrei să faci, cu oră sau fără.</span></div>
          <div className="next-do"><button className="btn primary" onClick={() => openTalk()}><Icon name="mic" size={20} />Vorbește</button></div>
        </section>
      )}

      {data.work && (
        <div className="running"><i aria-hidden="true" /><span className="grow"><b>{data.work.project}</b> {span(data.work.minutes)}</span>
          <button className="btn small" onClick={() => act("work_stop")}>Oprește ceasul</button></div>
      )}

      <Noticed cards={data.noticed} learned={data.noticed.length < 3 ? data.learned[0] : undefined} />

      {data.day.events.length > 0 && (
        <Section title="În calendar">
          <ul className="plans soft">{data.day.events.map((e, i) => (
            <li className={`plan ${e.end_time && e.end_time < hhmm ? "done" : ""}`} key={i}><span className="plan-body"><span className="when">{e.time || "azi"}</span>
              <span className="what"><span className="t">{e.title}</span>{(e.end_time || e.place) && <span className="sub">{[e.end_time && `până la ${e.end_time}`, e.place].filter(Boolean).join(", ")}</span>}</span></span></li>
          ))}</ul>
        </Section>
      )}

      {also.length > 0 && <Section title="Tot acum"><ul className="plans">{also.map((p) => <PlanRow key={p.id} p={p} onOpen={(x) => setSel(x.id)} />)}</ul></Section>}
      {later.length > 0 && <Section title="Mai târziu"><ul className="plans">{later.map((p) => <PlanRow key={p.id} p={p} onOpen={(x) => setSel(x.id)} />)}</ul></Section>}
      {anytime.length > 0 && <Section title="Oricând azi"><ul className="plans untimed">{anytime.map((p) => <PlanRow key={p.id} p={p} onOpen={(x) => setSel(x.id)} />)}</ul></Section>}

      {doneCount > 0 && (
        <details className="fold">
          <summary>Gata până acum: {count(doneCount, "lucru", "lucruri")}<Icon name="down" size={18} /></summary>
          <ul className="plans">
            {closed.map((p) => <PlanRow key={p.id} p={p} onOpen={(x) => setSel(x.id)} />)}
            {data.day.did.map((d, i) => (
              <li className="plan done" key={`d${i}`}><span className="plan-body"><span className="when">{d.time || ""}</span><span className="what"><span className="t">{cap(d.title)}</span></span></span>
                <span className="check done"><Icon name="check" size={18} /></span></li>
            ))}
          </ul>
        </details>
      )}

      {data.tomorrow.length > 0 && (
        <Section title="Mâine">
          <ul className="plans soft">{data.tomorrow.map((p) => (
            <li key={p.id} className={`plan ${p.mine ? "" : "kairo"}`}><button className="plan-body" onClick={() => setSel(p.id)}>
              <span className="when">{p.time || ""}</span><span className="what"><span className="t">{p.title}</span></span></button>
              {!p.mine && <span className="by-kairo"><Icon name="spark" size={18} /></span>}</li>
          ))}</ul>
        </Section>
      )}

      <Section title="Pe scurt">
        <div className="glance">
          <button className="glance-row" onClick={() => go("azi", "liste")}><span>Liste</span>
            <span className="v">{data.lists.length ? data.lists.slice(0, 2).map((l) => `${l.name} ${l.left}`).join(", ") : "goale"}<Icon name="chevron" size={16} /></span></button>
          <button className="glance-row" onClick={() => go("bani")}><span>Bani azi</span>
            <span className="v">{data.money.today_out || data.money.today_in ? <>
              {data.money.today_out > 0 && <Money minor={-data.money.today_out} />}{data.money.today_in > 0 && <span className="good"><Money minor={data.money.today_in} sign /></span>}</> : "nimic notat"}</span></button>
          <button className="glance-row" onClick={() => go("bani")}><span>Spre 30.000 €</span>
            <span className="v"><span className="meter" aria-hidden="true"><i style={{ width: `${Math.max(1, Math.min(100, data.money.goal.pct))}%` }} /></span>{String(data.money.goal.pct).replace(".", ",")}%</span></button>
          {data.food && <button className="glance-row" onClick={() => go("tu")}><span>Mâncare</span>
            <span className="v">{data.food.meals ? `${data.food.kcal_mid} din ${data.food.target} kcal` : "nicio masă notată"}</span></button>}
          {data.printer && <div className="glance-row"><span className="cut">{data.printer.job || "Imprimanta"}</span>
            <span className="v">{data.printer.online ? data.printer.line : "nu răspunde"}</span></div>}
          {data.bus?.message && <div className="glance-row"><span>Autobuz</span><span className="v wrap">{data.bus.message}</span></div>}
        </div>
      </Section>

      <PlanSheet p={picked} tokens={data.tokens_left} emergency={data.emergency_left} onClose={() => setSel(null)} />
    </div>
  );
}
