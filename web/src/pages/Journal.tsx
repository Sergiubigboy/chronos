import { useCallback, useEffect, useRef, useState } from "react";
import { act, api, ApiError, ToolResult } from "../lib/api";
import { forget, useLive } from "../lib/live";
import { go } from "../lib/nav";
import { cap, count, dayLong, hm, relDay } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { PinPad } from "../components/PinPad";
import { Empty, PageHead, Section, Sheet, Waiting } from "../components/ui";

type Day = { day: string; label: string; entries: number; photos: number; first_text: string | null };
type Entry = { id: number; ts: string; kind: string; text: string; source: string; period_from?: string; period_to?: string };
type DayFull = { day: string; label: string; entries: Entry[]; photos: { id: number; filename: string; caption?: string }[] };
type List = { today: string; days: Day[]; stats: { entries: number; days: number; streak: number; photos: number };
  on_this_day: { memories: { day: string; years_ago: number; entries: { text: string }[] }[] } };

/** The journal has its own PIN and locks itself; every page of it goes through here. */
function useJournal<T>(url: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(async () => {
    try { setData(await api.get<T>(url)); setError(null); }
    catch (e) { setError(e as ApiError); if ((e as ApiError).status === 423) setData(null); }
  }, [url]);
  useEffect(() => { setData(null); load(); }, [load]);
  useLive((e) => { if (e.type === "resync" || (e.type === "tool" && String(e.data?.name).startsWith("journal_"))) load(); });
  return { data, error, load, locked: error?.status === 423 };
}

function Lock({ onOpen }: { onOpen: () => void }) {
  const [len, setLen] = useState(4);
  useEffect(() => { api.get<{ journal_pin_len: number }>("/api/auth/status").then((s) => setLen(s.journal_pin_len || 4)).catch(() => {}); }, []);
  return (
    <div className="lock">
      <Icon name="lock" size={28} />
      <h1>Jurnalul e încuiat</h1>
      <PinPad length={len} onSubmit={async (pin) => {
        try { await api.post("/api/journal/unlock", { pin }); onOpen(); return null; } catch (e) { return (e as ApiError).message; }
      }} />
    </div>
  );
}

export function Journal({ day }: { day: string | null }) { return day ? <DayView day={day} /> : <Days />; }

function Days() {
  const { data, error, load, locked } = useJournal<List>("/api/journal/days");
  const [older, setOlder] = useState<Day[]>([]);
  const [end, setEnd] = useState(false);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ id: number; day: string; snippet: string }[] | null>(null);
  useEffect(() => {
    const t = q.trim();
    if (!t) { setFound(null); return; }
    let gone = false;
    const h = setTimeout(() => api.get<{ results: any[] }>(`/api/journal/search?q=${encodeURIComponent(t)}`)
      .then((r) => { if (!gone) setFound(r.results); }).catch((e) => toast(e.message, { bad: true })), 220);
    return () => { gone = true; clearTimeout(h); };
  }, [q]);

  if (locked) return <Lock onOpen={load} />;
  if (!data) return <Waiting error={error} retry={load} title="Jurnal" />;
  const memory = data.on_this_day.memories[0];
  const days = [...data.days, ...older.filter((o) => !data.days.some((d) => d.day === o.day))];
  const more = async () => {
    try {
      const r = await api.get<List>(`/api/journal/days?before=${days[days.length - 1].day}`);
      setOlder((o) => [...o, ...r.days]); setEnd(r.days.length < 40);
    } catch (e) { toast((e as Error).message, { bad: true }); }
  };
  let month = "";
  return (
    <>
      <PageHead title="Jurnal" sub={data.stats.streak > 1 ? `${count(data.stats.streak, "zi", "zile")} la rând. ${cap(count(data.stats.days, "zi scrisă", "zile scrise"))} cu totul.` : data.stats.days ? `${count(data.stats.days, "zi scrisă", "zile scrise")} până acum.` : undefined}>
        <button className="btn small quiet" onClick={async () => { await api.post("/api/journal/lock").catch(() => {}); forget("/api/journal"); load(); }}><Icon name="lock" size={16} />Încuie</button>
      </PageHead>

      <Writer today={data.today} onSaved={load} />

      {memory && (
        <button className="memory" onClick={() => go("jurnal", memory.day)}>
          <span className="memory-k">Acum {memory.years_ago === 1 ? "un an" : `${memory.years_ago} ani`}, în aceeași zi</span>
          <span className="memory-t">{memory.entries[0].text}</span>
        </button>
      )}

      <Section title="Zile">
        <label className="search"><Icon name="search" size={18} /><input type="search" placeholder="Caută în jurnal" aria-label="Caută în jurnal" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        {found ? <>
          {!found.length && <Empty>Nimic cu „{q.trim()}”.</Empty>}
          <ul className="days">{found.map((r) => (
            <li key={r.id}><button onClick={() => go("jurnal", r.day)}><span className="d-label">{relDay(r.day)}</span>
              <span className="d-text">{r.snippet.split(/[[\]]/).map((s, i) => (i % 2 ? <mark key={i}>{s}</mark> : s))}</span></button></li>
          ))}</ul>
        </> : <>
          {!days.length && <Empty>Încă nimic scris. Prima intrare poate fi o singură propoziție.</Empty>}
          <ul className="days">{days.map((d) => {
            const m = new Date(`${d.day}T12:00`).toLocaleDateString("ro-RO", { month: "long", year: "numeric" });
            const head = m !== month ? (month = m) : null;
            return (
              <li key={d.day}>{head && <h3 className="day">{cap(head)}</h3>}
                <button onClick={() => go("jurnal", d.day)}>
                  <span className="d-label">{new Date(`${d.day}T12:00`).toLocaleDateString("ro-RO", { weekday: "short" }).replace(".", "")}<b>{+d.day.slice(8)}</b></span>
                  <span className="d-text">{d.first_text || (d.photos ? count(d.photos, "poză", "poze") : "")}
                    {(d.entries > 1 || (d.photos > 0 && d.first_text)) && <small>{[d.entries > 1 && count(d.entries, "intrare", "intrări"), d.photos > 0 && count(d.photos, "poză", "poze")].filter(Boolean).join(", ")}</small>}</span>
                </button></li>
            );
          })}</ul>
          {data.days.length >= 40 && !end && <button className="btn quiet wide" onClick={more}>Mai vechi</button>}
        </>}
      </Section>
    </>
  );
}

/** Nothing written is ever lost: the draft stays on the device until the server has it. */
function Writer({ today, day, onSaved }: { today?: string; day?: string; onSaved: () => void }) {
  const key = `kairo-draft-${day || "azi"}`;
  const [text, setText] = useState(() => localStorage.getItem(key) || "");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const rec = useRef<any>(null);
  const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
  useEffect(() => { if (text) localStorage.setItem(key, text); else localStorage.removeItem(key); }, [text, key]);
  useEffect(() => { const a = area.current; if (a) { a.style.height = "auto"; a.style.height = `${a.scrollHeight}px`; } }, [text]);
  useEffect(() => () => { try { rec.current?.stop(); } catch { /* not running */ } }, []);

  async function save() {
    if (!text.trim() || busy) return;
    rec.current?.stop();
    setBusy(true);
    try {
      const r = await api.tool<ToolResult & { noted?: string }>("journal_add", { text: text.trim(), day });
      if (r.ok) { setText(""); toast(r.noted || r.message); } else toast(r.message, { bad: true });
      onSaved();
    } catch (e) { toast((e as Error).message, { bad: true }); onSaved(); } // a lock that came meanwhile shows the PIN; the draft waits
    finally { setBusy(false); }
  }
  function dictate() {
    if (listening) { rec.current?.stop(); return; }
    const r = new SR();
    rec.current = r;
    r.lang = "ro-RO"; r.interimResults = false; r.continuous = true;
    r.onresult = (e: any) => setText((t) => [t.trimEnd(), ...Array.from(e.results).slice(e.resultIndex).map((x: any) => x[0].transcript.trim())].filter(Boolean).join(" "));
    r.onerror = (e: any) => { if (e.error === "not-allowed") toast("N-am acces la microfon.", { bad: true }); };
    r.onend = () => { rec.current = null; setListening(false); };
    r.start(); setListening(true);
  }
  async function photo(f: File) {
    const fd = new FormData(); fd.append("file", f); if (day) fd.append("day", day);
    setBusy(true);
    try { const r = await api.post<{ message: string }>("/api/journal/photo", fd); toast(r.message); onSaved(); }
    catch (e) { toast((e as Error).message, { bad: true }); }
    finally { setBusy(false); }
  }
  return (
    <section className="writer">
      <textarea ref={area} rows={day ? 2 : 4} aria-label="Scrie în jurnal" placeholder={day ? "Mai adaugă ceva la ziua asta" : "Cum a fost azi? Ce vrei să faci mâine?"} value={text}
        onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) save(); }} />
      <div className="writer-bar">
        {SR && <button className={`icon-btn ${listening ? "live" : ""}`} aria-label={listening ? "Oprește dictarea" : "Dictează"} aria-pressed={listening} onClick={dictate}><Icon name="mic" /></button>}
        <button className="icon-btn" aria-label="Adaugă o poză" disabled={busy} onClick={() => file.current?.click()}><Icon name="camera" /></button>
        <input ref={file} type="file" accept="image/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) photo(f); e.target.value = ""; }} />
        <span className="hint">{listening ? "Te ascult, vorbește liniștit." : today && new Date().toLocaleDateString("sv") !== today ? "Până la 5 dimineața scrii tot la ziua de ieri." : ""}</span>
        <button className="btn primary" onClick={save} disabled={!text.trim() || busy}>Salvează</button>
      </div>
    </section>
  );
}

function DayView({ day }: { day: string }) {
  const { data, error, load, locked } = useJournal<DayFull>(`/api/journal/day/${encodeURIComponent(day)}`);
  const [edit, setEdit] = useState<Entry | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const back = { label: "Jurnal", go: () => go("jurnal") };
  if (locked) return <Lock onOpen={load} />;
  if (!data) return <><PageHead title={cap(dayLong(day))} back={back} /><Waiting error={error} retry={load} /></>;
  const entries = data.entries.filter((e) => e.kind === "entry" || e.kind === "period");
  const summaries = data.entries.filter((e) => e.kind.includes("summary") && e.text);
  return (
    <>
      <PageHead title={cap(dayLong(day))} back={back} sub={day.slice(0, 4) !== String(new Date().getFullYear()) ? day.slice(0, 4) : undefined} />
      {entries.map((e) => (
        <article className="entry" key={e.id}>
          <p>{e.text}</p>
          <footer><span>{e.kind === "period" ? `perioada ${e.period_from} – ${e.period_to}` : hm(e.ts)}</span>
            <button className="link" onClick={() => setEdit(e)}>Modifică</button></footer>
        </article>
      ))}
      {summaries.map((s) => <article className="entry summary" key={s.id}><h2>Pe scurt</h2><p>{s.text}</p></article>)}
      {!entries.length && !summaries.length && !data.photos.length && <Empty>Nimic scris în ziua asta.</Empty>}
      {data.photos.length > 0 && <div className="photos">{data.photos.map((p) => (
        <button key={p.id} aria-label={p.caption || "Deschide poza"} onClick={() => setPhoto(p.filename)}><img src={`/api/photos/journal/${p.filename}`} alt={p.caption || ""} loading="lazy" /></button>))}</div>}
      <Writer day={day} onSaved={load} />
      {edit && <EntrySheet key={edit.id} entry={edit} onClose={(changed) => { setEdit(null); if (changed) load(); }} />}
      <Sheet open={!!photo} onClose={() => setPhoto(null)} title="Poză">{photo && <img className="big-photo" src={`/api/photos/journal/${photo}`} alt="" />}</Sheet>
    </>
  );
}

function EntrySheet({ entry, onClose }: { entry: Entry; onClose: (changed: boolean) => void }) {
  const [text, setText] = useState(entry.text);
  const [sure, setSure] = useState(false);
  const run = async (tool: string, args: Record<string, unknown>) => { const r = await act(tool, args); if (r.ok) onClose(true); };
  return (
    <Sheet open onClose={() => onClose(false)} title="Modifică intrarea">
      <textarea className="input tall" aria-label="Textul intrării" value={text} onChange={(e) => setText(e.target.value)} />
      <button className="btn primary wide" disabled={!text.trim() || text === entry.text} onClick={() => run("journal_edit", { id: entry.id, text: text.trim() })}>Salvează</button>
      <button className="btn quiet wide danger-text" onClick={() => (sure ? run("journal_delete", { id: entry.id }) : setSure(true))}><Icon name="trash" size={18} />{sure ? "Sigur? Nu se poate recupera" : "Șterge"}</button>
    </Sheet>
  );
}
