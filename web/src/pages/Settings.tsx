import { ReactNode, useEffect, useState } from "react";
import { act, api, ApiError } from "../lib/api";
import { toast } from "../lib/toast";
import { go } from "../lib/nav";
import { getTheme, setTheme, Theme } from "../lib/theme";
import { Icon } from "../components/Icon";
import { Cal, CalendarSetup, ShortcutSetup } from "../components/PhoneSetup";
import { PrinterSetup } from "../components/PrinterSetup";
import { PageHead, Seg, Stepper, Toggle, Waiting } from "../components/ui";

type Pref = { key: string; type: string; label: string; group: string; help?: string; value: any; min?: number; max?: number; step?: number; unit?: string; choices?: string[] };
type S = { calendars: Cal[]; prefs: Pref[]; usage: { message: string }; integrations: { name: string; ok: boolean; hint: string }[]; rituals: Record<string, string>; backups: string[] };

const CHOICE_RO: Record<string, string> = { auto: "auto", gentle: "blând", normal: "normal", firm: "ferm", "1": "doar mesaj", "2": "normal", "3": "insistent" };
const STEP_RO = ["Telegram", "Voce", "Lumini", "Insistă", "Ratat"];
const ORDER = ["Cât insistă", "Planuri", "Ritualuri", "Voce", "Bani", "Imprimantă", "Mâncare", "Costuri", "Schimbări în cod", "General"];
const ABOUT: Record<string, string> = {
  "Cât insistă": "amânări, pași, ton", Planuri: "când îți amintește, ce învață", Ritualuri: "dimineața, seara, rapoarte", Voce: "când închide singur",
  Bani: "bugetul pe lună", Imprimantă: "ce printează, când e gata", Mâncare: "mese și calorii", Costuri: "limite pe zi", "Schimbări în cod": "actualizări și modificări", General: "numele lui",
};
const WEEK: [string, string][] = [["MO", "luni"], ["TU", "marți"], ["WE", "miercuri"], ["TH", "joi"], ["FR", "vineri"], ["SA", "sâmbătă"], ["SU", "duminică"]];
const RITUALS: Record<string, [string, string][]> = {
  ritual_morning: [["morning", "La ora"]], ritual_evening: [["evening", "La ora"]], ritual_weekly: [["weekly", "În fiecare"]],
  ritual_money: [["money_weekly", "Săptămânal"], ["money_monthly", "Lunar, pe data de"]],
};

function Fold({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  return <details className="fold set"><summary><span className="grow">{title}{about && <small>{about}</small>}</span><Icon name="down" size={18} /></summary><div className="fold-in">{children}</div></details>;
}

export function Settings() {
  const [s, setS] = useState<S | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [theme, setT] = useState<Theme>(getTheme());
  const load = () => api.get<S>("/api/settings").then((x) => { setS(x); setError(null); }).catch(setError);
  useEffect(() => { load(); }, []);

  async function set(key: string, value: unknown) {
    setS((x) => x && { ...x, prefs: x.prefs.map((p) => (p.key === key ? { ...p, value } : p)) });
    try {
      const r = await api.post<{ ok: boolean; message: string }>("/api/settings", { key, value });
      toast(r.message, { bad: !r.ok });
      if (!r.ok) load();
    } catch (e) { toast((e as Error).message, { bad: true }); load(); }
  }
  const back = { label: "Tu", go: () => go("tu") };
  if (!s) return <><PageHead title="Setări" back={back} /><Waiting error={error} retry={load} /></>;
  const groups = [...new Set(s.prefs.map((p) => p.group))].sort((a, b) => (ORDER.indexOf(a) + 99) % 99 - (ORDER.indexOf(b) + 99) % 99);

  return (
    <>
      <PageHead title="Setări" back={back} sub="Le poți schimba și vorbind: „lasă-mă să amân de 3 ori pe zi”." />

      <div className="field look"><span>Aspect</span>
        <Seg label="Aspect" value={theme} onChange={(t) => { setTheme(t); setT(t); }} options={[["dark", "Întunecat"], ["light", "Luminos"], ["sun", "După soare"], ["system", "Auto"]]} /></div>

      {groups.map((g) => (
        <Fold key={g} title={g} about={ABOUT[g]}>
          {s.prefs.filter((p) => p.group === g).map((p) => (
            <div className={`set-row ${p.type}`} key={p.key}>
              <div className="grow"><span className="t">{p.label}</span>{p.help && <span className="sub">{p.help}</span>}</div>
              <Control p={p} set={(v) => set(p.key, v)} />
              {RITUALS[p.key] && p.value && RITUALS[p.key].map(([r, l]) => <Ritual key={r} label={l} at={s.rituals[r]}
                onChange={async (at) => { const x = await act("system_set_ritual_time", { ritual: r, at }); if (x.ok) setS((o) => o && { ...o, rituals: { ...o.rituals, [r]: at } }); }} />)}
            </div>
          ))}
          {g === "Imprimantă" && <PrinterSetup />}
          {g === "Costuri" && <p className="hint">{s.usage.message}</p>}
        </Fold>
      ))}

      <Fold title="Calendar" about={s.calendars.length ? s.calendars.map((c) => c.name).join(", ") : "Google sau iCloud, doar citire"}><CalendarSetup list={s.calendars} onChange={load} /></Fold>
      <Fold title="Legătura cu iPhone-ul" about="Siri și plățile care se notează singure"><ShortcutSetup /></Fold>

      <Fold title="Conexiuni" about={`${s.integrations.filter((i) => i.ok).length} din ${s.integrations.length} pornite`}>
        <ul className="lines">{s.integrations.map((i) => (
          <li className="line" key={i.name}><span className="grow"><span className="t">{i.name}</span>{!i.ok && <span className="sub">lipsește {i.hint}</span>}</span><span className={`v ${i.ok ? "good" : "muted"}`}>{i.ok ? "pornit" : "oprit"}</span></li>
        ))}</ul>
      </Fold>

      <Fold title="Backup" about="automat, în fiecare noapte">
        <div className="set-row"><div className="grow"><span className="t">{s.backups.length ? s.backups[s.backups.length - 1] : "Niciun backup încă"}</span></div>
          <button className="btn small" onClick={async () => {
            try { const r = await api.post<{ file: string }>("/api/backup"); toast(`Backup făcut: ${r.file}`); load(); } catch (e) { toast((e as Error).message, { bad: true }); }
          }}>Fă unul acum</button></div>
      </Fold>

      <button className="btn quiet wide" onClick={async () => { await api.post("/api/auth/logout").catch(() => {}); location.reload(); }}>Deconectează aparatul ăsta</button>
    </>
  );
}

function Control({ p, set }: { p: Pref; set: (v: unknown) => void }) {
  if (p.type === "bool") return <Toggle label={p.label} on={!!p.value} onChange={set} />;
  if (p.type === "int" || p.type === "float") return <Stepper label={p.label} value={Number(p.value)} min={p.min} max={p.max} step={p.step || 1} fmt={p.type === "float" ? (v) => `${v.toFixed(2).replace(/0$/, "").replace(/\.0$/, "").replace(".", ",")} ${p.unit || "$"}` : undefined} onChange={set} />;
  if (p.type === "choice") return <Seg label={p.label} value={String(p.value)} options={p.choices!.map((c) => [c, CHOICE_RO[c] || c])} onChange={set} />;
  if (p.type === "ladder") return <Ladder value={String(p.value)} onChange={set} />;
  if (p.type === "times") return <Times value={String(p.value)} onChange={set} />;
  return <input className="input" key={String(p.value)} type={p.type === "time" ? "time" : "text"} aria-label={p.label} defaultValue={p.value}
    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} onBlur={(e) => (e.target.value || p.type === "text") && e.target.value !== String(p.value) && set(e.target.value)} />;
}

/** A list of hours, each with its own time field; clearing one removes it. */
function Times({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const list = value.split(",").filter(Boolean);
  const save = (l: string[]) => { const v = [...new Set(l.filter(Boolean))].sort().join(","); if (v && v !== value) onChange(v); };
  return (
    <div className="times">{list.map((t, i) => <input key={`${t}-${i}`} className="input" type="time" aria-label={`Ora ${i + 1}`} defaultValue={t} onBlur={(e) => e.target.value !== t && save(list.map((x, j) => (j === i ? e.target.value : x)))} />)}
      {list.length < 5 && <button className="icon-btn" aria-label="Încă o oră" onClick={() => save([...list, ["09:00", "12:00", "15:00", "18:00", "20:30", "21:30"].find((x) => !list.includes(x))!])}><Icon name="plus" size={18} /></button>}
      {list.length > 1 && <button className="icon-btn" aria-label="Scoate ultima oră" onClick={() => save(list.slice(0, -1))}><Icon name="close" size={18} /></button>}</div>
  );
}

function Ritual({ label, at, onChange }: { label: string; at: string; onChange: (at: string) => void }) {
  const [day, hour] = at.includes(" ") ? at.split(" ") : [null, at];
  const put = (d: string | null, h: string) => onChange(d ? `${d} ${h}` : h);
  return (
    <div className="ritual"><span>{label}</span>
      {day && (/^\d/.test(day)
        ? <select className="input" aria-label="Ziua din lună" value={day} onChange={(e) => put(e.target.value, hour)}>{Array.from({ length: 28 }, (_, i) => String(i + 1).padStart(2, "0")).map((d) => <option key={d} value={d}>{+d}</option>)}</select>
        : <select className="input" aria-label="Ziua" value={day} onChange={(e) => put(e.target.value, hour)}>{WEEK.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>)}
      <input className="input" type="time" aria-label="Ora" key={hour} defaultValue={hour} onBlur={(e) => e.target.value && e.target.value !== hour && put(day, e.target.value)} />
    </div>
  );
}

function Ladder({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const parts = value.split(",").map(Number);
  const setAt = (i: number, v: number) => {
    const p = [...parts]; p[i] = v;
    for (let j = i + 1; j < p.length; j++) p[j] = Math.max(p[j], p[j - 1] + 1);
    onChange(p.join(","));
  };
  const options = (i: number) => [...new Set([parts[i], 2, 5, 10, 15, 20, 25, 30, 40, 45, 60, 90, 120])].filter((x) => x > parts[i - 1]).sort((a, b) => a - b);
  return (
    <ol className="ladder">{parts.map((m, i) => (
      <li key={i}><span>{STEP_RO[i]}</span>
        {i === 0 ? <b>imediat</b> : <select className="input" aria-label={STEP_RO[i]} value={m} onChange={(e) => setAt(i, +e.target.value)}>{options(i).map((x) => <option key={x} value={x}>după {x} min</option>)}</select>}
      </li>
    ))}</ol>
  );
}
