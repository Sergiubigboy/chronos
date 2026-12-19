import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useData, useLive } from "../lib/live";
import { longDate } from "../lib/fmt";
import { DayRail } from "../components/DayRail";
import { Plan } from "./Today";
import { Money } from "./Money";
import { Journal } from "./Journal";
import { You } from "./You";

// The desk's big HDMI screen (Chromium kiosk on the Pi, /birou). Nothing to click: the panel's encoder,
// buttons and voice drive it. Left: the day. Right: a live terminal of what Kairo hears, says and does.

type Line = { id: string; ts: string; who: "tu" | "kairo" | "sys" | "tool"; text: string; via?: string };
type Msg = { id: number; ts: string; role: string; channel: string; text: string };
type T = { name: string; next: Plan | null; day: { items: Plan[] }; tokens_left: number };

const OPEN = ["planned", "active", "postponed"];
const VOICE_RO: Record<string, string> = { idle: "aștept", listening: "ascult", thinking: "mă gândesc", speaking: "vorbesc", muted: "focus" };
const BACK_TO_DAY_MS = 5 * 60 * 1000;
const hms = (d: Date) => d.toTimeString().slice(0, 8);

function lineFromMsg(m: Msg): Line {
  return { id: `m${m.id}`, ts: m.ts.slice(11, 19), who: m.role === "user" ? "tu" : "kairo", text: m.text, via: m.channel };
}

function Clock() {
  const [d, setD] = useState(new Date());
  useEffect(() => { const h = setInterval(() => setD(new Date()), 1000); return () => clearInterval(h); }, []);
  return (
    <div className="desk-clock">
      <div className="clock">{String(d.getHours()).padStart(2, "0")}:{String(d.getMinutes()).padStart(2, "0")}
        <span className="sec">{String(d.getSeconds()).padStart(2, "0")}</span></div>
      <div className="datebar"><span>{longDate(d)}</span></div>
    </div>
  );
}

function Countdown({ end }: { end: string }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const h = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(h); }, []);
  const left = Math.max(0, Math.round((new Date(end).getTime() - now) / 1000));
  return <span className="desk-badge">⏱ {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</span>;
}

export function Desk() {
  const { data } = useData<T>("/api/today", ["tool", "plan", "chat", "notify", "focus"]);
  const [lines, setLines] = useState<Line[]>([]);
  const [voice, setVoice] = useState("idle");
  const [level, setLevel] = useState(0);
  const [focus, setFocus] = useState(false);
  const [away, setAway] = useState(false);
  const [timer, setTimer] = useState<string | null>(null);
  const [page, setPage] = useState("azi");
  const log = useRef<HTMLDivElement>(null);
  const back = useRef<number | null>(null);

  const add = (l: Omit<Line, "id" | "ts"> & { ts?: string }) =>
    setLines((xs) => [...xs.slice(-300), { id: `${Date.now()}-${Math.random()}`, ts: l.ts || hms(new Date()), ...l }]);

  useEffect(() => {
    document.title = "Kairo · birou";
    document.body.classList.add("kiosk");
    api.get<{ messages: Msg[] }>("/api/chat/history").then((r) => setLines(r.messages.map(lineFromMsg))).catch(() => {});
    api.get<{ focus: boolean; timer_end: string | null; present: boolean | null }>("/api/desk/state")
      .then((s) => { setFocus(s.focus); setTimer(s.timer_end); setAway(s.present === false); if (s.focus) setVoice("muted"); }).catch(() => {});
    return () => document.body.classList.remove("kiosk");
  }, []);

  useLive((e) => {
    const d = e.data || {};
    if (e.type === "chat") setLines((xs) => xs.some((x) => x.id === `m${d.id}`) ? xs
      : [...xs.slice(-300), { ...lineFromMsg({ ...d, ts: "" } as Msg), ts: hms(new Date()) }]);
    else if (e.type === "tool") add({ who: "tool", text: d.name });
    else if (e.type === "voice_state") { setVoice(d.state); setLevel(d.level || 0); }
    else if (e.type === "focus") { setFocus(!!d.on); add({ who: "sys", text: d.on ? "mod focus pornit" : "mod focus oprit" }); }
    else if (e.type === "presence") { setAway(d.state === "leave"); add({ who: "sys", text: d.state === "leave" ? "ai plecat de la birou" : "ai venit la birou" }); }
    else if (e.type === "desk_timer") setTimer(d.end || null);
    else if (e.type === "desk_page") {
      setPage(d.page || "azi");
      if (back.current) clearTimeout(back.current);
      back.current = window.setTimeout(() => setPage("azi"), BACK_TO_DAY_MS);
    }
  });

  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }); }, [lines, page]);

  const items = data?.day.items || [];
  const open = items.filter((p) => p.mine && OPEN.includes(p.state));
  const marks = items.filter((p) => p.time).map((p) => ({ at: p.time!, kind: (p.mine ? "commitment" : "routine") as "commitment" | "routine", state: p.state, title: p.title }));
  const n = data?.next;

  const terminal = (
    <section className="desk-term" aria-label="Ce face Kairo">
      <div className="desk-term-bar"><span>kairo@birou</span><span className="faint">{lines.length} linii</span></div>
      <div className="desk-log" ref={log}>
        {lines.map((l) => (
          <div key={l.id} className={`dl ${l.who}`}>
            <span className="ts">{l.ts}</span>
            <span className="who">{l.who === "tool" ? "·" : l.who === "sys" ? "#" : l.who === "tu" ? `tu${l.via && l.via !== "web" ? "@" + l.via : ""}` : "kairo"}</span>
            <span className="tx">{l.who === "tool" ? `unealtă ${l.text}` : l.text}</span>
          </div>
        ))}
        <div className={`dl prompt ${voice}`}>
          <span className="ts">{hms(new Date())}</span><span className="who">kairo</span>
          <span className="tx">{VOICE_RO[voice] || voice}<span className="caret" /></span>
        </div>
      </div>
    </section>
  );

  const other = page === "bani" ? <Money /> : page === "jurnal" ? <Journal /> : page === "tu" ? <You /> : null;

  return (
    <div className={`desk ${away ? "away" : ""}`}>
      <header className="desk-head">
        <span className="brand"><span className="dot" />{data?.name || "Kairo"}</span>
        <span className="grow" />
        {timer && <Countdown end={timer} />}
        {focus && <span className="desk-badge warm">focus</span>}
        <span className={`desk-voice ${voice}`} style={{ ["--lvl" as string]: String(level) }}>
          <span className="ring" />{VOICE_RO[voice] || voice}
        </span>
      </header>

      {page === "chat" ? <div className="desk-full">{terminal}</div> : other ? <div className="desk-page">{other}</div> : (
        <div className="desk-grid">
          <section className="desk-day">
            <Clock />
            <DayRail marks={marks} />
            {n ? (
              <div className="next">
                <div>
                  <div className="when">{n.state === "active" ? "ACUM" : n.time ? `URMEAZĂ · ${n.time}` : "AZI, ORICÂND"}</div>
                  <div className="what">{n.title}</div>
                </div>
              </div>
            ) : <div className="next"><div><div className="when">ZIUA E LIBERĂ</div><div className="what">Nimic promis pentru azi.</div></div></div>}
            <div className="desk-plans">
              {open.map((p) => (
                <div key={p.id} className={`dp ${p.state === "active" ? "now" : ""}`}>
                  <span className="when">{p.time || "—"}</span><span className="t">{p.title}</span>
                </div>
              ))}
            </div>
            <div className="desk-keys faint">1 vorbește · 2 făcut · 3 amână{data ? ` (${data.tokens_left} rămase)` : ""}</div>
          </section>
          {terminal}
        </div>
      )}
    </div>
  );
}
