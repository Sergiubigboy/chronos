import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useData, useLive } from "../lib/live";
import type { Plan } from "../components/Plan";
import { Money } from "./Money";
import { You } from "./You";

// The desk's big HDMI screen (Chromium kiosk on the Pi, /birou). Nothing to click: the panel's encoder,
// buttons and voice drive it. It looks like a terminal multiplexer: panes with titles in their borders
// and a status line at the bottom. No clock: the round screen on the panel already shows the time.

type Line = { id: string; ts: string; who: "tu" | "kairo" | "sys" | "tool"; text: string; via?: string };
type Msg = { id: number; ts: string; role: string; channel: string; text: string };
type T = { name: string; next: Plan | null; day: { items: Plan[] }; tokens_left: number; printer: null | { active: boolean; percent?: number }; work: null | { project: string; minutes: number } };

const OPEN = ["planned", "active", "postponed"];
const VOICE_RO: Record<string, string> = { idle: "aștept", listening: "ascult", thinking: "gândesc", speaking: "vorbesc", muted: "somn", sleep: "somn" };
const VIA: Record<string, string> = { telegram: "tg", voice: "voce", desk: "birou" };
const WINDOWS: [string, string][] = [["azi", "azi"], ["bani", "bani"], ["jurnal", "jurnal"], ["tu", "tu"], ["chat", "conversație"]];
const BACK_TO_DAY_MS = 5 * 60 * 1000;
const hms = (d: Date) => d.toTimeString().slice(0, 8);
const BAR = 48;

function lineFromMsg(m: Msg): Line {
  return { id: `m${m.id}`, ts: m.ts.slice(11, 19), who: m.role === "user" ? "tu" : "kairo", text: m.text, via: m.channel };
}

function useNow(ms: number) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const h = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(h); }, [ms]);
  return now;
}

function minsTo(time: string | null | undefined, now: number): number | null {
  if (!time) return null;
  const [h, m] = time.split(":").map(Number);
  const d = new Date(now); d.setHours(h, m, 0, 0);
  return Math.round((d.getTime() - now) / 60000);
}

/** The day as a text progress bar, 06 → 24, with a mark for every plan. */
function DayBar({ items, now }: { items: Plan[]; now: number }) {
  const pos = (t: string) => { const [h, m] = t.split(":").map(Number); return Math.round(((h + m / 60 - 6) / 18) * (BAR - 1)); };
  const d = new Date(now);
  const at = Math.max(0, Math.min(BAR - 1, pos(`${d.getHours()}:${d.getMinutes()}`)));
  const cells: string[] = Array.from({ length: BAR }, (_, i) => (i < at ? "━" : "─"));
  const marks = new Set(items.filter((p) => p.mine && p.time).map((p) => pos(p.time!)).filter((i) => i >= 0 && i < BAR));
  marks.forEach((i) => { cells[i] = i < at ? "╋" : "┼"; });
  return (
    <div className="tm-daybar">
      <span className="faint">06 </span>
      <span className="past">{cells.slice(0, at).join("")}</span>
      <span className="here">●</span>
      <span className="faint">{cells.slice(at + 1).join("")}</span>
      <span className="faint"> 24</span>
    </div>
  );
}

function Pane({ title, right, children, grow, active }: { title: string; right?: string; children: React.ReactNode; grow?: number; active?: boolean }) {
  return (
    <section className={`tm-pane ${active ? "active" : ""}`} style={grow ? { flex: grow } : undefined}>
      <div className="tm-title"><span>{title}</span>{right && <span className="r">{right}</span>}</div>
      <div className="tm-body">{children}</div>
    </section>
  );
}

export function Desk() {
  const { data } = useData<T>("/api/today", ["tool", "plan", "chat", "notify", "focus", "printer"]);
  const [lines, setLines] = useState<Line[]>([]);
  const [voice, setVoice] = useState("idle");
  const [asleep, setAsleep] = useState(false);
  const [away, setAway] = useState(false);
  const [timer, setTimer] = useState<string | null>(null);
  const [page, setPage] = useState("azi");
  const log = useRef<HTMLDivElement>(null);
  const back = useRef<number | null>(null);
  const now = useNow(1000);

  const add = (l: Omit<Line, "id" | "ts"> & { ts?: string }) =>
    setLines((xs) => [...xs.slice(-300), { id: `${Date.now()}-${Math.random()}`, ts: l.ts || hms(new Date()), ...l }]);

  useEffect(() => {
    document.title = "Kairo · birou";
    document.body.classList.add("kiosk");
    document.documentElement.dataset.theme = "dark";
    api.get<{ messages: Msg[] }>("/api/chat/history").then((r) => setLines(r.messages.map(lineFromMsg))).catch(() => {});
    api.get<{ focus: boolean; timer_end: string | null; present: boolean | null }>("/api/desk/state")
      .then((s) => { setAsleep(s.focus); setTimer(s.timer_end); setAway(s.present === false); if (s.focus) setVoice("sleep"); }).catch(() => {});
    return () => document.body.classList.remove("kiosk");
  }, []);

  useLive((e) => {
    const d = e.data || {};
    if (e.type === "chat") setLines((xs) => xs.some((x) => x.id === `m${d.id}`) ? xs
      : [...xs.slice(-300), { ...lineFromMsg({ ...d, ts: "" } as Msg), ts: hms(new Date()) }]);
    else if (e.type === "tool") add({ who: "tool", text: d.name });
    else if (e.type === "voice_state") setVoice(d.state);
    else if (e.type === "focus") { setAsleep(!!d.on); add({ who: "sys", text: d.on ? "somn: tac, scriu doar pe Telegram" : "trezit" }); }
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
  const mine = items.filter((p) => p.mine);
  const open = mine.filter((p) => OPEN.includes(p.state));
  const n = data?.next;
  const nIn = n && n.state !== "active" ? minsTo(n.time, now) : null;
  const left = timer ? Math.max(0, Math.round((new Date(timer).getTime() - now) / 1000)) : 0;

  const terminal = (
    <Pane title="kairo" right={`${lines.length} linii`} grow={1.25} active={voice !== "idle" && voice !== "sleep"}>
      <div className="tm-log" ref={log}>
        {lines.map((l) => (
          <div key={l.id} className={`dl ${l.who}`}>
            <span className="ts">{l.ts}</span>
            <span className="who">{l.who === "tool" ? "·" : l.who === "sys" ? "#" : l.who === "tu" ? `tu${l.via && l.via !== "web" ? "@" + (VIA[l.via] || l.via) : ""}` : "kairo"}</span>
            <span className="tx">{l.who === "tool" ? `unealtă ${l.text}` : l.text}</span>
          </div>
        ))}
        <div className={`dl prompt ${voice}`}>
          <span className="ts" /><span className="who">{voice === "listening" ? "tu" : "kairo"}</span>
          <span className="tx">{voice === "idle" || voice === "sleep" ? "" : `${VOICE_RO[voice] || voice}…`}<span className="caret" /></span>
        </div>
      </div>
    </Pane>
  );

  const day = (
    <div className="tm-col">
      <Pane title="urmează" right={n ? (n.state === "active" ? "acum" : nIn != null ? (nIn >= 0 ? `în ${nIn} min` : `de ${-nIn} min`) : "azi") : ""}>
        {n ? (
          <div className="tm-next">
            <span className={n.state === "active" ? "sig" : "muted"}>{n.state === "active" ? "▶ " : "› "}{n.time || "--:--"}</span>
            <span className="t">{n.title}</span>
          </div>
        ) : <div className="tm-next muted">ziua e liberă</div>}
        <DayBar items={items} now={now} />
      </Pane>
      <Pane title="azi" right={`${open.length} deschise · ${data?.tokens_left ?? "-"} amânări`} grow={1}>
        <div className="tm-plans">
          {mine.map((p) => {
            const done = p.state === "done";
            const box = done ? "[x]" : p.state === "active" ? "[>]" : p.state === "postponed" ? "[~]" : OPEN.includes(p.state) ? "[ ]" : "[-]";
            return (
              <div key={p.id} className={`tp ${p.state} ${p.state === "active" ? "now" : ""}`}>
                <span className="box">{box}</span><span className="when">{p.time || "--:--"}</span><span className="t">{p.title}</span>
              </div>
            );
          })}
          {!mine.length && <div className="faint">nimic promis pentru azi</div>}
        </div>
      </Pane>
    </div>
  );

  const other = page === "bani" ? <Money /> : page === "jurnal" ? <p className="tm-private">Jurnalul nu se arată pe ecranul mare. Îl deschizi de pe telefon, cu PIN.</p> : page === "tu" ? <You /> : null;
  const win = WINDOWS.findIndex(([k]) => k === page);

  return (
    <div className={`desk tm ${away ? "away" : ""}`}>
      <div className="tm-main">
        {page === "chat" ? terminal : other ? <Pane title={page} grow={1}><div className="tm-page">{other}</div></Pane> : <>{day}{terminal}</>}
      </div>
      <footer className="tm-status">
        <span className="sess">[{(data?.name || "kairo").toLowerCase()}]</span>
        {WINDOWS.map(([k, label], i) => (
          <span key={k} className={i === win ? "win on" : "win"}>{i}:{label}{i === win ? "*" : ""}</span>
        ))}
        <span className="grow" />
        {timer && left > 0 && <span className="warm">⏱ {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</span>}
        {data?.work && <span className="muted">{data.work.project.toLowerCase()} {Math.floor(data.work.minutes / 60)}:{String(data.work.minutes % 60).padStart(2, "0")}</span>}
        {data?.printer?.active && <span className="muted">print {data.printer.percent}%</span>}
        {asleep && <span className="warm">somn</span>}
        {away && <span className="faint">plecat</span>}
        <span className={`vs ${voice}`}><span className="led" />{VOICE_RO[voice] || voice}</span>
      </footer>
    </div>
  );
}
