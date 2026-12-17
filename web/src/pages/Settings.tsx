import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { toast } from "../lib/toast";
import { go } from "../lib/nav";
import { Icon } from "../components/Icon";
import { Label, Stepper, Toggle } from "../components/ui";

type Pref = { key: string; type: string; label: string; group: string; help?: string; value: any; min?: number; max?: number; step?: number; choices?: string[] };
type S = { prefs: Pref[]; usage: { message: string; voice_usd: number; tts_usd: number; voice_limit_usd: number; tts_limit_usd: number };
  integrations: { name: string; ok: boolean; hint: string }[]; rituals: Record<string, string>; backups: string[] };
const CHOICE_RO: Record<string, string> = { auto: "auto", gentle: "blând", normal: "normal", firm: "ferm", "1": "doar mesaj", "2": "normal", "3": "insistent" };
const STEP_RO = ["Telegram", "voce", "LED-uri", "insistă", "ratat"];

export function Settings() {
  const [s, setS] = useState<S | null>(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || "dark");
  const load = () => api.get<S>("/api/settings").then(setS);
  useEffect(() => { load(); }, []);

  async function set(key: string, value: unknown) {
    setS((x) => x && { ...x, prefs: x.prefs.map((p) => (p.key === key ? { ...p, value } : p)) });
    const r = await api.post<{ ok: boolean; message: string }>("/api/settings", { key, value });
    toast(r.message);
    if (!r.ok) load();
  }
  function flipTheme(dark: boolean) {
    const t = dark ? "dark" : "light";
    document.documentElement.dataset.theme = t; localStorage.setItem("kairo-theme", t); setTheme(t);
  }
  if (!s) return null;
  const groups = [...new Set(s.prefs.map((p) => p.group))];

  return (
    <>
      <div className="topbar"><button className="btn ghost small" onClick={() => go("tu")}><Icon name="back" size={18} />Tu</button><h1>Setări</h1></div>
      <p className="muted" style={{ marginTop: 0, fontSize: 14 }}>Totul e reglabil, ca să testezi ce merge. Poți schimba la fel și vorbind: „pune 3 jetoane pe zi”.</p>

      <section className="section">
        <Label idx="00">Aspect</Label>
        <div className="row"><div className="grow">Temă întunecată</div><Toggle label="Temă întunecată" on={theme !== "light"} onChange={flipTheme} /></div>
      </section>

      {groups.map((g, gi) => (
        <section className="section" key={g}>
          <Label idx={String(gi + 1).padStart(2, "0")}>{g}</Label>
          <div className="rows">
            {s.prefs.filter((p) => p.group === g).map((p) => (
              <div className="row" key={p.key} style={p.type === "ladder" || p.type === "choice" ? { flexWrap: "wrap" } : undefined}>
                <div className="grow" style={p.type === "ladder" || p.type === "choice" ? { flexBasis: "100%" } : undefined}>
                  <div>{p.label}</div>{p.help && <div className="sub">{p.help}</div>}
                </div>
                {p.type === "bool" && <Toggle label={p.label} on={!!p.value} onChange={(v) => set(p.key, v)} />}
                {(p.type === "int" || p.type === "float") && <Stepper value={Number(p.value)} min={p.min} max={p.max} step={p.step || 1}
                  fmt={p.type === "float" ? (v) => `${v.toFixed(2)}$` : undefined} onChange={(v) => set(p.key, v)} />}
                {p.type === "choice" && <div className="seg" style={{ width: "100%" }}>{p.choices!.map((c) =>
                  <button key={c} aria-pressed={String(p.value) === c} onClick={() => set(p.key, c)}>{CHOICE_RO[c] || c}</button>)}</div>}
                {p.type === "ladder" && <Ladder value={String(p.value)} onChange={(v) => set(p.key, v)} />}
                {(p.type === "str" || p.type === "time" || p.type === "times") && <input className="input" style={{ maxWidth: p.type === "times" ? 200 : 160 }} inputMode={p.type === "str" ? undefined : "numeric"} defaultValue={p.value} onBlur={(e) => e.target.value !== p.value && set(p.key, e.target.value)} />}
              </div>
            ))}
          </div>
        </section>
      ))}

      <section className="section">
        <Label idx="◦">Costuri azi</Label>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>{s.usage.message}</p>
      </section>

      <section className="section">
        <Label idx="◦">Integrări</Label>
        <div className="rows">
          {s.integrations.map((i) => (
            <div className="row" key={i.name}><div className="grow">{i.name}<div className="sub mono">{i.hint}</div></div>
              <span className={`state ${i.ok ? "done" : ""}`}>{i.ok ? "conectat" : "simulator / oprit"}</span></div>
          ))}
        </div>
      </section>

      <section className="section">
        <Label idx="◦">Backup</Label>
        <div className="row"><div className="grow"><div>{s.backups.length ? s.backups[s.backups.length - 1] : "Niciun backup încă"}</div><div className="sub">automat în fiecare noapte</div></div>
          <button className="btn small" onClick={async () => { const r = await api.post<{ file: string }>("/api/backup"); toast(`Backup: ${r.file}`); load(); }}>Acum</button></div>
        <button className="btn ghost mt" onClick={async () => { await api.post("/api/auth/logout"); location.reload(); }}>Ieși de pe dispozitiv</button>
      </section>
    </>
  );
}

function Ladder({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const parts = value.split(",").map(Number);
  const setAt = (i: number, v: number) => {
    const p = [...parts]; p[i] = v;
    for (let j = i + 1; j < p.length; j++) p[j] = Math.max(p[j], p[j - 1] + 1);
    onChange(p.join(","));
  };
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 6, width: "100%", marginTop: 8 }}>
      {parts.map((m, i) => (
        <div key={i} style={{ textAlign: "center" }}>
          <div className="faint mono" style={{ fontSize: 10.5, textTransform: "uppercase" }}>{STEP_RO[i]}</div>
          {i === 0 ? <div className="mono" style={{ padding: "8px 0" }}>0′</div> : (
            <select className="select" style={{ minHeight: 38, padding: "4px 6px", fontFamily: "var(--mono)", fontSize: 14 }} value={m} onChange={(e) => setAt(i, +e.target.value)}>
              {[2, 5, 10, 15, 20, 25, 30, 40, 45, 60, 90, 120].filter((x) => x > parts[i - 1]).map((x) => <option key={x} value={x}>{x}′</option>)}
            </select>
          )}
        </div>
      ))}
    </div>
  );
}
