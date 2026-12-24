import { FormEvent, useEffect, useState } from "react";
import { api } from "../lib/api";
import { toast } from "../lib/toast";

type Msg = { message: string };
export type Cal = { name: string; ok: boolean | null; at?: string; error?: string };

/** Reads his calendar through its private link. Read only: nothing is ever written there. */
export function CalendarSetup({ list, onChange }: { list: Cal[]; onChange: () => void }) {
  const [kind, setKind] = useState<"Google" | "iCloud" | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (path: string, body: unknown) => {
    setBusy(true);
    try { toast((await api.post<Msg>(path, body)).message); setUrl(""); setKind(null); onChange(); } catch (e) { toast((e as Error).message, { bad: true }); }
    setBusy(false);
  };
  return (
    <>
      {list.map((c) => (
        <div className="set-row" key={c.name}><div className="grow"><span className="t">{c.name}</span><span className={`sub ${c.ok === false ? "bad" : ""}`}>{c.ok === false ? "nu mai răspunde linkul" : "îl citesc la jumătate de oră"}</span></div>
          <button className="btn small" disabled={busy} onClick={() => send("/api/calendar/forget", { name: c.name })}>Dezleagă</button></div>
      ))}
      <p className="hint">Kairo doar citește. Vede cursurile și întâlnirile, ți le spune dimineața și te oprește când pui ceva peste ele.</p>
      <div className="chips">{(["Google", "iCloud"] as const).map((k) => <button key={k} className="chip" aria-pressed={kind === k} onClick={() => setKind(kind === k ? null : k)}>Leagă {k}</button>)}</div>
      {kind && (
        <form className="steps-form" onSubmit={(e: FormEvent) => { e.preventDefault(); send("/api/calendar", { name: list.some((c) => c.name === kind) ? `${kind} ${list.length + 1}` : kind, url: url.trim() }); }}>
          <ol className="steps">{kind === "Google" ? <>
            <li>De pe laptop, deschide <a href="https://calendar.google.com/calendar/u/0/r/settings" target="_blank" rel="noreferrer">setările Google Calendar</a>.</li>
            <li>În stânga, apasă pe calendarul tău.</li>
            <li>Jos, copiază „Adresa secretă în format iCal”.</li></> : <>
            <li>Pe iPhone, în Calendar, apasă „Calendare”, apoi (i) lângă calendarul tău.</li>
            <li>Pornește „Calendar public” și apasă „Partajați linkul”.</li>
            <li>Cine are linkul vede calendarul, deci nu îl da mai departe.</li></>}
          </ol>
          <div className="pick"><input className="input" inputMode="url" autoComplete="off" autoCapitalize="none" spellCheck={false} placeholder="lipește linkul aici" aria-label="Linkul calendarului" value={url} onChange={(e) => setUrl(e.target.value)} />
            <button className="btn primary" disabled={busy || !url.trim()}>{busy ? "Citesc…" : "Leagă"}</button></div>
        </form>
      )}
    </>
  );
}

const copy = async (t: string) => {
  try { await navigator.clipboard.writeText(t); toast("Copiat."); } catch { toast("Ține apăsat pe text ca să-l copiezi.", { bad: true }); }
};

/** "Hey Siri, Kairo": an iPhone shortcut that sends one sentence and reads the answer aloud. */
export function ShortcutSetup() {
  const [key, setKey] = useState<string | null | undefined>(undefined);
  useEffect(() => { api.get<{ key: string | null }>("/api/shortcut").then((r) => setKey(r.key)).catch(() => setKey(null)); }, []);
  const put = async (off: boolean) => { try { setKey((await api.post<{ key: string | null }>("/api/shortcut", { off })).key); } catch (e) { toast((e as Error).message, { bad: true }); } };
  if (key === undefined) return null;
  if (!key) return (
    <div className="set-row"><div className="grow"><span className="t">„Hei Siri, Kairo”</span><span className="sub">vorbești cu el fără să deschizi aplicația, cât ești pe rețeaua de acasă</span></div>
      <button className="btn small" onClick={() => put(false)}>Pornește</button></div>
  );
  const url = `${location.origin}/api/say`;
  const Row = ({ label, value }: { label: string; value: string }) => <div className="copy"><span>{label}</span><code>{value}</code><button type="button" className="btn small" onClick={() => copy(value)}>Copiază</button></div>;
  return (
    <>
      <ol className="steps">
        <li>În aplicația Scurtături apasă + și numește scurtătura „Kairo”.</li>
        <li>Adaugă „Dictează text”.</li>
        <li>Adaugă „Obține conținutul adresei URL” și pune adresa: <Row label="Adresa" value={url} /></li>
        <li>La acea acțiune alege metoda POST și adaugă un antet: <Row label="Cheie" value="x-kairo-key" /><Row label="Valoare" value={key} /></li>
        <li>La corp alege JSON, cu un câmp text numit <b>text</b> și valoarea „Text dictat”.</li>
        <li>La final adaugă „Rostește textul”.</li>
      </ol>
      <p className="hint">Apoi spui „Hei Siri, Kairo”. Poți să o pui și pe Action Button sau pe ecranul principal.</p>
      <div className="chips"><button className="chip" onClick={() => put(false)}>Altă cheie</button><button className="chip" onClick={() => put(true)}>Oprește</button></div>
    </>
  );
}
