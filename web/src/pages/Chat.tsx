import { FormEvent, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useLive } from "../lib/live";
import { hm } from "../lib/fmt";
import { Icon } from "../components/Icon";

type Msg = { id: number; ts: string; role: string; channel: string; text: string; meta?: { buttons?: { text: string; data: string }[][]; via?: string } | null };
const CH: Record<string, string> = { telegram: "telegram", web: "web", voice: "voce", scheduler: "", agent: "" };

export function Chat() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => { api.get<{ messages: Msg[] }>("/api/chat/history").then((r) => setMsgs(r.messages)); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs.length, busy]);
  useLive((e) => {
    if (e.type === "chat") setMsgs((m) => (m.some((x) => x.id === e.data.id) ? m : [...m, { ...e.data, ts: new Date().toISOString().slice(0, 19), meta: e.data.meta }]));
  });

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText(""); setBusy(true);
    try { await api.post("/api/chat", { text: t }); } finally { setBusy(false); }
  }
  async function photo(f: File) {
    const fd = new FormData(); fd.append("file", f); fd.append("text", text); setText(""); setBusy(true);
    try { await api.post("/api/chat/photo", fd); } finally { setBusy(false); }
  }

  return (
    <>
      <div className="topbar"><h1>Chat</h1><span className="pill">același ca pe Telegram</span></div>
      <div className="chat" aria-live="polite">
        {msgs.length === 0 && <p className="muted">Scrie-mi orice: „am dat 45 pe filament”, „ce fac mâine?”, „pune muzică”.</p>}
        {msgs.map((m) => (
          <div key={m.id} className={`msg ${m.role === "user" ? "user" : "assistant"}`}>
            {m.text}
            {m.meta?.buttons && (
              <div className="btns">{m.meta.buttons.flat().map((b) => (
                <button key={b.data} className="btn small" onClick={() => api.post("/api/chat/button", { data: b.data })}>{b.text}</button>
              ))}</div>
            )}
            <div className="meta">{hm(m.ts)}{CH[m.channel] ? ` · ${CH[m.channel]}` : ""}{m.meta?.via === "quick" ? " · instant" : ""}</div>
          </div>
        ))}
        {busy && <div className="msg assistant"><span className="typing"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>
      <div className="composer">
        <form onSubmit={send}>
          <button type="button" className="btn icon ghost" aria-label="Trimite o poză" onClick={() => file.current?.click()}><Icon name="camera" /></button>
          <input ref={file} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && photo(e.target.files[0])} />
          <input className="input" placeholder="Scrie…" value={text} onChange={(e) => setText(e.target.value)} enterKeyHint="send" />
          <button className="btn icon primary" aria-label="Trimite" disabled={!text.trim() || busy} style={{ borderRadius: 999 }}><Icon name="send" /></button>
        </form>
      </div>
    </>
  );
}
