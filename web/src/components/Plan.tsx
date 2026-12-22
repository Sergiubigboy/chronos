import { FormEvent, useEffect, useState } from "react";
import { act } from "../lib/api";
import { count, STATE_RO } from "../lib/fmt";
import { Icon } from "./Icon";
import { Sheet } from "./ui";

export type Plan = {
  id: number; title: string; day: string; at: string | null; until: string | null; mine: number; strict: number; importance: number;
  habit_id: number | null; state: string; postponed_count: number; origin: string; actions: string; time: string | null; until_time: string | null;
  proof?: string; notes?: string; free_move?: boolean;
};
const OPEN = ["planned", "active", "postponed"];
export const isOpen = (p: Plan) => OPEN.includes(p.state);
export const finish = (p: Plan) => act("plans_done", { id: p.id }, { tool: "plans_reopen", args: { id: p.id } });

export function about(p: Plan) {
  if (!p.mine) return p.actions || "Kairo face singur";
  const bits = [p.origin === "obicei" ? "obicei" : p.origin === "jurnal" ? "din jurnal" : "ai zis tu"];
  if (p.until_time && p.time) bits.push(`până la ${p.until_time}`);
  if (!p.strict) bits.push("doar te întreb");
  if (p.postponed_count) bits.push(`amânat de ${p.postponed_count === 1 ? "o dată" : `${p.postponed_count} ori`}`);
  if (p.proof === "photo") bits.push("cere o poză");
  if (p.proof === "nfc") bits.push("se confirmă la tag");
  return bits.join(", ");
}

export function PlanRow({ p, onOpen }: { p: Plan; onOpen: (p: Plan) => void }) {
  const open = isOpen(p);
  return (
    <li className={`plan ${p.state} ${p.mine ? "" : "kairo"}`}>
      <button className="plan-body" onClick={() => onOpen(p)}>
        <span className="when">{p.time || ""}</span>
        <span className="what"><span className="t">{p.title}</span>
          <span className="sub">{open || p.state === "done" ? about(p) : STATE_RO[p.state] || p.state}</span></span>
      </button>
      {p.mine ? (
        <button className={`check ${p.state}`} aria-label={p.state === "done" ? `${p.title}: făcut` : `Bifează: ${p.title}`} disabled={!open} onClick={() => finish(p)}>
          {p.state === "missed" || p.state === "skipped" || p.state === "cancelled" ? <Icon name="close" size={16} /> : <Icon name="check" size={18} />}
        </button>
      ) : <span className="by-kairo" title="Kairo face singur"><Icon name="spark" size={18} /></span>}
    </li>
  );
}

/** So many minutes after now, or after the plan's own hour when that is still ahead. */
function later(p: Plan | null, min: number) {
  const now = new Date(), at = p?.at ? new Date(p.at) : now;
  const d = new Date(Math.max(+now, +at) + min * 60000);
  const today = d.toDateString() === now.toDateString();
  return { day: today ? "azi" as const : "mâine" as const, time: d.toTimeString().slice(0, 5) };
}

export function PlanSheet({ p, tokens, emergency, onClose }: { p: Plan | null; tokens: number; emergency: number; onClose: () => void }) {
  const [day, setDay] = useState<"azi" | "mâine">("azi");
  const [time, setTime] = useState("");
  const [sure, setSure] = useState(false);
  useEffect(() => { const t = later(p, 60); setDay(t.day); setTime(t.time); setSure(false); }, [p?.id, p?.time, p?.day]);
  const run = async (name: string, args: Record<string, unknown>, undo = false) => {
    const r = await act(name, args, undo && p ? { tool: "plans_reopen", args: { id: p.id } } : undefined);
    if (r.ok) onClose();
    return r;
  };
  if (!p) return null;
  const open = isOpen(p);
  const future = p.day > new Date().toLocaleDateString("sv");
  const free = !!p.free_move;
  const shift = (to: string) => (free ? run("plans_move", { id: p.id, when: to }) : run("plans_postpone", { id: p.id, until: to }));
  const by = (min: number) => { const t = later(p, min); shift(`${t.day} ${t.time}`); };
  const move = (e: FormEvent) => { e.preventDefault(); if (time) shift(`${day} ${time}`); };
  const drop = async () => {
    const r = await act("plans_cancel", { id: p.id, reason: "nu azi" }, { tool: "plans_reopen", args: { id: p.id } });
    if (r.ok) onClose(); else setSure(true);
  };
  return (
    <Sheet open onClose={onClose} title={p.title}>
      <p className="sheet-sub">{[p.time ? `la ${p.time}` : p.mine ? "oricând" : null, about(p)].filter(Boolean).join(", ")}</p>
      {p.notes && <p>{p.notes}</p>}
      {p.mine && open && <>
        <button className="btn primary wide" onClick={async () => { const r = await finish(p); if (r.ok) onClose(); }}><Icon name="check" size={20} />Făcut</button>
        <div className="group">
          <div className="group-head"><span>Mută-l</span><small>{free ? "" : tokens ? `mai ai ${count(tokens, "amânare", "amânări")} azi` : "nu mai ai amânări azi"}</small></div>
          {(free || tokens > 0) && <>
            <div className="trio">
              <button className="btn" onClick={() => by(30)}>+30 min</button>
              <button className="btn" onClick={() => by(60)}>+1 oră</button>
              <button className="btn" disabled={future} onClick={() => shift(p.time ? `mâine ${p.time}` : "mâine")}>Mâine</button>
            </div>
            <form className="pick" onSubmit={move}>
              <select className="input" aria-label="Ziua" value={day} onChange={(e) => setDay(e.target.value as "azi")}><option value="azi">azi</option><option value="mâine">mâine</option></select>
              <input className="input" type="time" aria-label="Ora" value={time} onChange={(e) => setTime(e.target.value)} />
              <button className="btn">Mută</button>
            </form>
          </>}
        </div>
        {sure && emergency > 0 ? (
          <div className="warn"><p>E prea aproape ca să renunți pur și simplu. O urgență adevărată se notează și apare în raport. Mai ai {count(emergency, "ieșire", "ieșiri")} luna asta.</p>
            <button className="btn danger" onClick={() => run("plans_cancel", { id: p.id, reason: "urgență", emergency: true })}>E o urgență</button></div>
        ) : <button className="btn quiet wide" onClick={drop}>{p.strict ? "Renunț la el" : "Nu azi"}</button>}
      </>}
      {!open && p.mine === 1 && (p.state === "missed"
        ? <button className="btn wide" onClick={() => run("life_log", { what: p.title })}>L-am făcut totuși</button>
        : p.state !== "excused" && <button className="btn wide" onClick={() => run("plans_reopen", { id: p.id })}><Icon name="undo" size={18} />Nu e făcut, redeschide</button>)}
      {p.habit_id && open && p.mine === 1 && (
        <button className="btn quiet wide" onClick={() => run("habits_update", { id: p.habit_id, strict: !p.strict })}>
          {p.strict ? "Doar întreabă-mă de el" : "Ține-mă strict de el"}
        </button>
      )}
      {!p.mine && <>
        <button className="btn primary wide" onClick={() => run("plans_run_actions", { id: p.id })}>Rulează acum</button>
        {open && <button className="btn quiet wide" onClick={() => run("plans_cancel", { id: p.id, reason: "nu azi" }, true)}>Nu azi</button>}
      </>}
    </Sheet>
  );
}
