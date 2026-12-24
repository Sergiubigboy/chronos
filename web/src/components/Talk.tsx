import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useLive } from "../lib/live";
import { count, hm, relDay } from "../lib/fmt";
import { Phase, useVoice } from "../lib/voice";
import { toast } from "../lib/toast";
import { Icon } from "./Icon";
import { Md } from "./Md";

/* The one conversation: voice, typing and photos, all to the same brain. On the phone it covers the page;
   on a wide screen it stays open beside it. */

type Msg = { id: number; role: string; channel?: string; text: string; ts?: string; meta?: { buttons?: { text: string; data: string }[][] } | null };
type Row = { id: number | string; role: string; text: string; ts?: string; channel?: string; buttons?: { text: string; data: string }[] };

const PHASE_RO: Record<Phase, string> = {
  off: "", connecting: "Mă conectez…", listening: "Te ascult", speaking: "Vorbesc", thinking: "Mă uit…", closing: "Închid",
};
const CHANNEL_RO: Record<string, string> = { voice: "voce", telegram: "Telegram", jurnal: "din jurnal", desk: "de la birou" };
const EXAMPLES = ["mâine la 10 sun la notar", "am dat 45 pe filament", "am fost la sală", "ce am de făcut azi?"];

export function Talk({ open, docked, start, onClose }: { open: boolean; docked: boolean; start: { mode: "voice" | "text"; n: number }; onClose: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [older, setOlder] = useState(true);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [used, setUsed] = useState<string | null>(null);
  const v = useVoice();
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const stick = useRef(true);

  const load = useCallback(() => api.get<{ messages: Msg[] }>("/api/chat/history").then((r) => { setMsgs(r.messages); setOlder(r.messages.length >= 50); }).catch(() => {}), []);
  useEffect(() => { if (open) { stick.current = true; load(); } else v.clear(); }, [open, load, v.clear]);
  useLive((e) => {
    if (e.type === "resync" && open) load();
    if (e.type === "chat") setMsgs((m) => (m.some((x) => x.id === e.data.id) ? m : [...m, { ts: new Date().toLocaleString("sv").replace(" ", "T"), ...e.data }]));
  });

  // what is being said right now sits at the end, until the server's own record of it arrives
  const recent = msgs.slice(-6);
  const live = v.lines.filter((l) => !recent.some((m) => m.channel === "voice" && m.role === l.role && m.text === l.text.trim()));
  const rows: Row[] = [...msgs.map((m) => ({ ...m, buttons: m.meta?.buttons?.flat() })), ...live];
  const lastText = rows[rows.length - 1]?.text;
  useEffect(() => { if (open && stick.current) log.current?.scrollTo({ top: log.current.scrollHeight }); }, [open, rows.length, lastText, busy]);

  async function more() {
    const el = log.current!, before = el.scrollHeight;
    try {
      const r = await api.get<{ messages: Msg[] }>(`/api/chat/history?before=${msgs[0].id}`);
      setOlder(r.messages.length >= 50); stick.current = false;
      setMsgs((m) => [...r.messages.filter((x) => !m.some((y) => y.id === x.id)), ...m]);
      requestAnimationFrame(() => { el.scrollTop += el.scrollHeight - before; });
    } catch (e) { toast((e as Error).message, { bad: true }); }
  }

  const ask = useCallback(async (t: string) => {
    setBusy(true); setFailed(null); stick.current = true;
    try { await api.post("/api/chat", { text: t }); await load(); }
    catch (x) { setFailed(t); v.setError((x as Error).message); }
    finally { setBusy(false); }
  }, [load, v.setError]);

  const { start: listen, stop: hang } = v;
  useEffect(() => {
    if (!open) { hang(); return; }
    if (!start.n) return;
    if (start.mode === "voice") listen(ask);
    else input.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, start.n]);
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { if (docked) hang(); else onClose(); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, docked, onClose, hang]);

  function send(e?: FormEvent) {
    e?.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText(""); v.setError(null);
    if (input.current) input.current.style.height = "";
    stick.current = true;
    if (!v.say(t)) ask(t);
  }
  async function photo(f: File) {
    const fd = new FormData(); fd.append("file", f); fd.append("text", text);
    setText(""); setBusy(true);
    try { await api.post("/api/chat/photo", fd); await load(); } catch (e) { v.setError((e as Error).message); } finally { setBusy(false); }
  }
  async function press(b: { text: string; data: string }) {
    if (used) return;
    setUsed(b.data);
    try { await api.post("/api/chat/button", { data: b.data }); await load(); }
    catch (e) { toast((e as Error).message, { bad: true }); }
    finally { setUsed(null); }
  }

  if (!open) return null;
  const on = v.phase !== "off";
  let day = "";
  return (
    <aside className={`talk ${docked ? "docked" : ""}`} role={docked ? "complementary" : "dialog"} aria-modal={docked ? undefined : true} aria-label="Conversația cu Kairo">
      <header className="talk-top">
        <h2>Conversație</h2>
        {!docked && <button className="icon-btn" aria-label="Închide" onClick={onClose}><Icon name="close" /></button>}
      </header>

      <div className="talk-log" ref={log} aria-live="polite"
        onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        {older && msgs.length >= 50 && <button className="btn small quiet talk-more" onClick={more}>Mesaje mai vechi</button>}
        {!rows.length && (
          <div className="talk-hint">
            <p>Spune-i orice, cum i-ai spune unui om. El pune lucrurile la locul lor.</p>
            {EXAMPLES.map((x) => <button key={x} className="example" onClick={() => { setText(x); input.current?.focus(); }}>„{x}”</button>)}
          </div>
        )}
        {rows.map((m, i) => {
          const d = m.ts?.slice(0, 10);
          const head = d && d !== day ? ((day = d), relDay(d)) : null;
          const via = m.channel && CHANNEL_RO[m.channel];
          const fresh = i >= rows.length - 6;
          return (
            <div key={m.id} className={`msg ${m.role === "user" ? "mine" : ""}`}>
              {head && <div className="msg-day">{head}</div>}
              <div className="msg-body">{m.role === "user" ? m.text : <Md text={m.text} />}</div>
              {m.buttons && fresh && <div className="msg-btns">{m.buttons.map((b) => (
                <button key={b.data} className="btn small" disabled={!!used} onClick={() => press(b)}>{b.text}</button>))}</div>}
              {m.ts && <div className="msg-meta">{hm(m.ts)}{via ? `, ${via}` : ""}</div>}
            </div>
          );
        })}
        {busy && <div className="msg"><div className="msg-body"><span className="typing" aria-label="Kairo scrie"><i /><i /><i /></span></div></div>}
      </div>

      <div className="talk-dock">
        {v.error && <div className="err" role="alert">{v.error}{failed && <button className="link" onClick={() => { v.setError(null); ask(failed); }}>Încearcă din nou</button>}</div>}
        {on && (
          <div className={`voice-bar ${v.phase}`} ref={v.level as never}>
            <span className="wave" aria-hidden="true"><i /><i /><i /><i /><i /></span>
            <span className="voice-say" role="status"><b>{PHASE_RO[v.phase]}</b>
              <small>{v.left != null ? `închid în ${count(v.left, "secundă", "secunde")}` : "taci sau zi „gata” ca să închei"}</small></span>
            <button className="btn small" onClick={hang}><Icon name="stop" size={16} />Oprește</button>
          </div>
        )}
        <form onSubmit={send} className="composer">
          <button type="button" className="icon-btn" aria-label="Trimite o poză" onClick={() => file.current?.click()}><Icon name="camera" /></button>
          <input ref={file} type="file" accept="image/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) photo(f); e.target.value = ""; }} />
          <textarea ref={input} rows={1} placeholder="Scrie-i lui Kairo" aria-label="Mesaj" value={text} enterKeyHint="send"
            onChange={(e) => { setText(e.target.value); e.target.style.height = ""; e.target.style.height = `${Math.min(140, e.target.scrollHeight)}px`; }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
          {text.trim() || on
            ? <button className="round" aria-label="Trimite" disabled={!text.trim() || busy}><Icon name="send" /></button>
            : <button type="button" className="round" aria-label="Vorbește" onClick={() => listen(ask)}><Icon name="mic" /></button>}
        </form>
      </div>
    </aside>
  );
}
