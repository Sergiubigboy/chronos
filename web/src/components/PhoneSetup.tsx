import { FormEvent, useEffect, useState } from "react";
import { api } from "../lib/api";
import { relDay } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Seg } from "./ui";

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

type Link = { key: string | null; last_payment: string | null };

/** One key for the iPhone, two uses: "Hey Siri, Kairo", and payments that write themselves down. */
export function ShortcutSetup() {
  const [link, setLink] = useState<Link | null>(null);
  const [show, setShow] = useState<"plati" | "siri" | null>(null);
  const [old, setOld] = useState(false);
  const load = () => api.get<Link>("/api/shortcut").then(setLink).catch((e) => toast(e.message, { bad: true }));
  useEffect(() => { load(); }, []);
  const put = async (off: boolean) => { try { await api.post("/api/shortcut", { off }); await load(); } catch (e) { toast((e as Error).message, { bad: true }); } };
  if (!link) return null;
  if (!link.key) return (
    <div className="set-row"><div className="grow"><span className="t">Leagă iPhone-ul</span><span className="sub">îl configurezi o dată, în câteva minute</span></div>
      <button className="btn small" onClick={() => put(false)}>Pornește</button></div>
  );
  const Row = ({ label, value }: { label: string; value: string }) => <div className="copy"><span>{label}</span><code>{value}</code><button type="button" className="btn small" onClick={() => copy(value)}>Copiază</button></div>;
  const post = (path: string) => <>
    <li>Adaugă „Obține conținutul adresei URL” și pune adresa: <Row label="Adresa" value={`${location.origin}${path}`} /></li>
    <li>La acea acțiune alege metoda POST și adaugă un antet: <Row label="Cheie" value="x-kairo-key" /><Row label="Valoare" value={link.key!} /></li></>;
  const pick = (k: "plati" | "siri") => setShow(show === k ? null : k);
  return (
    <>
      <p className="hint">{link.last_payment ? `Ultima plată a venit singură ${relDay(link.last_payment.slice(0, 10))}, la ${link.last_payment.slice(11, 16)}.` : "Nicio plată venită de pe telefon încă."}</p>
      <div className="chips"><button className="chip" aria-pressed={show === "plati"} onClick={() => pick("plati")}>Plăți automate</button><button className="chip" aria-pressed={show === "siri"} onClick={() => pick("siri")}>„Hei Siri, Kairo”</button></div>
      {show === "plati" && <>
        <p className="hint setup-why">Când banca îți trimite o notificare, telefonul o dă mai departe și plata apare la Bani. Codurile și reclamele nu se păstrează.</p>
        <Seg label="Versiunea de iOS" value={old ? "26" : "27"} options={[["27", "iOS 27"], ["26", "Mai vechi"]]} onChange={(v) => setOld(v === "26")} />
        <ol className="steps">
          <li>În aplicația Scurtături intră la Automatizare și apasă +.</li>
          {old ? <li>Alege „Tranzacție” sau „Portofel” și cardurile tale. Prinde doar plățile cu Apple Pay.</li> : <li>Alege „Notificare” și aplicația băncii tale. Pentru mai multe bănci faci câte una.</li>}
          <li>Alege „Execută imediat”, ca să nu te mai întrebe.</li>
          {post("/api/phone")}
          {old ? <li>La corp alege JSON și adaugă trei câmpuri text din „Intrare scurtătură”: <b>amount</b> cu suma, <b>merchant</b> cu comerciantul și <b>card</b> cu numele cardului.</li>
            : <li>La corp alege JSON și adaugă două câmpuri text din „Intrare scurtătură”: <b>title</b> cu titlul și <b>text</b> cu textul notificării.</li>}
        </ol>
        <p className="hint">Telefonul trebuie să ajungă la Pi: acasă merge direct, iar de oriunde merge cu Tailscale. Numele exacte ale butoanelor pot diferi puțin.</p>
      </>}
      {show === "siri" && <ol className="steps">
        <li>În aplicația Scurtături apasă + și numește scurtătura „Kairo”.</li>
        <li>Adaugă „Dictează text”.</li>
        {post("/api/say")}
        <li>La corp alege JSON, cu un câmp text numit <b>text</b> și valoarea „Text dictat”.</li>
        <li>La final adaugă „Rostește textul”. Apoi spui „Hei Siri, Kairo”.</li>
      </ol>}
      <div className="chips"><button className="chip" onClick={() => put(false)}>Altă cheie</button><button className="chip" onClick={() => put(true)}>Oprește legătura</button></div>
    </>
  );
}
