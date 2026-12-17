import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../lib/api";
import { hm, todayIso } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Icon } from "../components/Icon";
import { PinPad } from "../components/PinPad";
import { Empty, Label } from "../components/ui";

type Day = { day: string; label: string; entries: number; photos: number; first_text: string; has_summary: number };
type Entry = { id: number; ts: string; kind: string; text: string; source: string; period_from?: string; period_to?: string };
type DayFull = { day: string; label: string; entries: Entry[]; photos: { id: number; filename: string }[] };
type List = { days: Day[]; stats: { entries: number; days: number; streak: number; photos: number }; on_this_day: { memories: { day: string; years_ago: number; entries: { text: string }[] }[] } };

export function Journal() {
  const [locked, setLocked] = useState<boolean | null>(null);
  const [list, setList] = useState<List | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ id: number; day: string; snippet: string }[] | null>(null);

  const load = () => api.get<List>("/api/journal/days").then((l) => { setList(l); setLocked(false); })
    .catch((e: ApiError) => setLocked(e.status === 423 ? true : false));
  useEffect(() => { load(); }, []);

  if (locked === null) return null;
  if (locked) return (
    <div className="lock">
      <div>
        <Icon name="lock" size={26} />
        <p className="muted" style={{ marginTop: 8 }}>Jurnalul e blocat</p>
        <PinPad onSubmit={async (pin) => {
          try { await api.post("/api/journal/unlock", { pin }); load(); return true; } catch { return false; }
        }} />
      </div>
    </div>
  );

  if (open) return <DayView day={open} onBack={() => { setOpen(null); load(); }} />;

  async function search(e: FormEvent) {
    e.preventDefault();
    if (!q.trim()) { setResults(null); return; }
    const r = await api.get<{ results: any[] }>(`/api/journal/search?q=${encodeURIComponent(q)}`);
    setResults(r.results);
  }

  const memory = list?.on_this_day.memories[0];
  const today = todayIso();
  return (
    <>
      <div className="topbar"><h1>Jurnal</h1>
        <div className="actions">
          <button className="btn small" onClick={async () => { await api.post("/api/journal/lock"); setLocked(true); }}><Icon name="lock" size={16} />Blochează</button>
        </div>
      </div>

      {list && (
        <div className="grid-2">
          <div className="stat"><div className="k">Șir de zile</div><div className="v">{list.stats.streak}</div><div className="d">zile la rând</div></div>
          <div className="stat"><div className="k">Total</div><div className="v">{list.stats.days}</div><div className="d">zile · {list.stats.photos} poze</div></div>
        </div>
      )}

      <Writer day={today} onSaved={load} />

      {memory && (
        <div className="otd">
          <div className="mono faint" style={{ fontSize: 11.5, letterSpacing: ".06em" }}>ACUM {memory.years_ago} {memory.years_ago === 1 ? "AN" : "ANI"} · {memory.day}</div>
          {memory.entries[0].text.slice(0, 280)}
        </div>
      )}

      <form onSubmit={search} className="mt" style={{ position: "relative" }}>
        <input className="input" placeholder="Caută în jurnal" value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setResults(null); }} style={{ paddingLeft: 40 }} />
        <span style={{ position: "absolute", left: 12, top: 12, color: "var(--faint)" }}><Icon name="search" size={20} /></span>
      </form>

      {results ? (
        <section className="section">
          <Label>{results.length} rezultate</Label>
          <div className="rows">
            {results.map((r) => (
              <button key={r.id} className="row button" onClick={() => setOpen(r.day)}>
                <span className="meta faint">{r.day}</span>
                <div className="grow" style={{ fontSize: 14 }} dangerouslySetInnerHTML={{ __html: esc(r.snippet).replace(/\[/g, "<b>").replace(/\]/g, "</b>") }} />
              </button>
            ))}
          </div>
        </section>
      ) : (
        <section className="section">
          <Label idx="01">Zile</Label>
          <div className="rows">
            {list?.days.map((d) => (
              <button key={d.day} className="row button" onClick={() => setOpen(d.day)}>
                <div className="grow">
                  <div className="between"><span style={{ fontWeight: 500 }}>{d.label}</span>
                    <span className="meta faint">{d.entries}{d.photos ? ` · ${d.photos} foto` : ""}</span></div>
                  <div className="sub t" style={{ fontSize: 14, color: "var(--muted)" }}>{d.first_text}</div>
                </div>
              </button>
            ))}
            {!list?.days.length && <Empty>Încă nimic scris. Prima intrare poate fi o singură propoziție.</Empty>}
          </div>
        </section>
      )}
    </>
  );
}

function esc(s: string) { return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!)); }

function Writer({ day, onSaved }: { day: string; onSaved: () => void }) {
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

  async function save() {
    if (!text.trim()) return;
    const r = await api.tool<{ ok: boolean; message: string; noted?: string }>("journal_add", { text, day });
    toast(r.noted || r.message); setText(""); onSaved();
  }
  function dictate() {
    if (!SR) return;
    const rec = new SR();
    rec.lang = "ro-RO"; rec.interimResults = false; rec.continuous = true;
    rec.onresult = (e: any) => setText((t) => (t ? t + " " : "") + Array.from(e.results).slice(e.resultIndex).map((r: any) => r[0].transcript).join(" "));
    rec.onend = () => setListening(false);
    rec.start(); setListening(true);
  }
  async function photo(f: File) {
    const fd = new FormData(); fd.append("file", f); fd.append("day", day);
    const r = await api.post<{ message: string }>("/api/journal/photo", fd);
    toast(r.message); onSaved();
  }
  return (
    <section className="section">
      <Label idx="00">Azi</Label>
      <textarea className="textarea" placeholder="Ce s-a întâmplat azi? Ce vrei să faci mâine? Kairo notează singur ce reiese." value={text} onChange={(e) => setText(e.target.value)} />
      <div className="between mt">
        <div className="row-actions">
          {SR && <button className="btn icon" aria-label="Dictează" onClick={dictate} style={listening ? { borderColor: "var(--signal)", color: "var(--signal)" } : undefined}><Icon name="mic" /></button>}
          <button className="btn icon" aria-label="Adaugă poză" onClick={() => file.current?.click()}><Icon name="camera" /></button>
          <input ref={file} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && photo(e.target.files[0])} />
        </div>
        <button className="btn primary" onClick={save} disabled={!text.trim()}>Salvează</button>
      </div>
    </section>
  );
}

function DayView({ day, onBack }: { day: string; onBack: () => void }) {
  const [d, setD] = useState<DayFull | null>(null);
  const load = () => api.get<DayFull>(`/api/journal/day/${day}`).then(setD);
  useEffect(() => { load(); }, [day]);
  if (!d) return null;
  const entries = d.entries.filter((e) => e.kind === "entry" || e.kind === "period");
  const summaries = d.entries.filter((e) => e.kind.includes("summary") && e.text);
  return (
    <>
      <div className="topbar">
        <button className="btn ghost small" onClick={onBack}><Icon name="back" size={18} />Jurnal</button>
      </div>
      <div className="day-head"><h3>{d.label}</h3></div>
      {entries.map((e) => (
        <div className="entry" key={e.id}>
          <div className="time">{e.kind === "period" ? `PERIOADA ${e.period_from} – ${e.period_to}` : hm(e.ts)} · {e.source}</div>
          <p>{e.text}</p>
        </div>
      ))}
      {summaries.map((s) => (
        <div className="entry summary" key={s.id}><div className="time">REZUMAT</div><p>{s.text}</p></div>
      ))}
      {d.photos.length > 0 && (
        <div className="photos">{d.photos.map((p) => <img key={p.id} src={`/api/photos/journal/${p.filename}`} alt="" loading="lazy" />)}</div>
      )}
      <Writer day={day} onSaved={load} />
    </>
  );
}
