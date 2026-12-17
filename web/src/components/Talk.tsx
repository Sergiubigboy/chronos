import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useLive } from "../lib/live";
import { hm } from "../lib/fmt";
import { Icon } from "./Icon";

/* The one conversation. Opens listening straight away (Gemini Live through the core), hangs up by itself
   after a few quiet seconds or when Sergiu says "gata". Typing and photos go to the same brain. */

type Msg = { id: number | string; role: string; channel?: string; text: string; ts?: string;
  meta?: { buttons?: { text: string; data: string }[][]; via?: string } | null };
type Phase = "off" | "connecting" | "listening" | "speaking" | "thinking" | "closing";
type Info = { ready: boolean; idle_s: number; brain: string; default: string };

const WORKLET = `class Cap extends AudioWorkletProcessor{constructor(o){super();this.r=o.processorOptions.ratio;this.buf=[];this.acc=0}
process(i){const ch=i[0][0];if(!ch)return true;let peak=0;for(let k=0;k<ch.length;k++){this.acc+=1;if(this.acc>=this.r){this.acc-=this.r;
const v=Math.max(-1,Math.min(1,ch[k]));this.buf.push(v<0?v*32768:v*32767)}peak=Math.max(peak,Math.abs(ch[k]))}
if(this.buf.length>=1600){this.port.postMessage({pcm:Int16Array.from(this.buf).buffer,peak});this.buf=[]}return true}}
registerProcessor("cap",Cap)`;
const VOICE_THRESHOLD = 0.06; // mic peak above this counts as "he's talking"
const PHASE_RO: Record<Phase, string> = {
  off: "", connecting: "Mă conectez…", listening: "Te ascult", speaking: "Vorbesc", thinking: "Mă uit…", closing: "Închid",
};

export function Talk({ open, start, onClose }: { open: boolean; start: "voice" | "text"; onClose: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [live, setLive] = useState<Msg[]>([]);
  const [phase, setPhase] = useState<Phase>("off");
  const [left, setLeft] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<Info | null>(null);
  const level = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const s = useRef({
    ws: null as WebSocket | null, cap: null as AudioContext | null, play: null as AudioContext | null, stream: null as MediaStream | null,
    nextT: 0, sources: new Set<AudioBufferSourceNode>(), last: 0, pending: 0, ending: false, heard: "" as string | number, said: "" as string | number, n: 0,
  });

  useEffect(() => {
    if (!open) return;
    api.get<{ messages: Msg[] }>("/api/chat/history").then((r) => setMsgs(r.messages.slice(-12))).catch(() => {});
    api.get<Info>("/api/voice/models").then(setInfo).catch(() => setInfo({ ready: false, idle_s: 8, brain: "offline", default: "" }));
  }, [open]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs.length, live.length, busy, live[live.length - 1]?.text]);
  useLive((e) => {
    if (e.type === "chat" && e.data.channel !== "voice") setMsgs((m) => (m.some((x) => x.id === e.data.id) ? m : [...m, e.data]));
  });

  const rec = useRef<any>(null);
  const playing = () => s.current.sources.size > 0;

  const stop = useCallback(() => {
    try { rec.current?.stop(); } catch { /* not running */ }
    const r = s.current;
    const w = r.ws; r.ws = null;
    if (w && w.readyState <= 1) w.close();
    r.sources.forEach((x) => { try { x.stop(); } catch { /* done */ } }); r.sources.clear();
    r.stream?.getTracks().forEach((t) => t.stop());
    r.cap?.close().catch(() => {}); r.play?.close().catch(() => {});
    r.stream = null; r.cap = null; r.play = null; r.pending = 0; r.ending = false;
    setPhase("off"); setLeft(null);
    if (level.current) level.current.style.setProperty("--lvl", "0");
  }, []);

  const append = (role: "user" | "assistant", chunk: string) => {
    const r = s.current;
    const key = role === "user" ? "heard" : "said";
    const other = role === "user" ? "said" : "heard";
    r[other] = "";
    if (!r[key]) { r[key] = `v${++r.n}`; const id = r[key]; setLive((l) => [...l, { id, role, text: chunk, channel: "voice" }]); }
    else { const id = r[key]; setLive((l) => l.map((m) => (m.id === id ? { ...m, text: m.text + chunk } : m))); }
  };

  const startVoice = useCallback(async () => {
    setErr(null);
    if (!info?.ready) { dictate(); return; }
    const r = s.current;
    try {
      r.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch { setErr("N-am acces la microfon. Dă-i voie din browser și apasă din nou."); return; }
    r.cap = new AudioContext(); r.play = new AudioContext({ sampleRate: 24000 }); r.nextT = 0;
    await r.cap.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" })));
    const node = new AudioWorkletNode(r.cap, "cap", { processorOptions: { ratio: r.cap.sampleRate / 16000 } });
    r.cap.createMediaStreamSource(r.stream).connect(node);
    r.last = Date.now();
    node.port.onmessage = (e) => {
      const lvl = Math.min(1, e.data.peak * 3);
      level.current?.style.setProperty("--lvl", lvl.toFixed(2));
      if (e.data.peak > VOICE_THRESHOLD) r.last = Date.now();
      if (r.ws && r.ws.readyState === 1) r.ws.send(e.data.pcm);
    };
    const model = localStorage.getItem("kairo.voiceModel") || "";
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/voice/live${model ? `?model=${encodeURIComponent(model)}` : ""}`);
    ws.binaryType = "arraybuffer"; r.ws = ws; setPhase("connecting");
    ws.onmessage = (m) => {
      if (typeof m.data !== "string") {
        const pcm = new Int16Array(m.data), f = new Float32Array(pcm.length);
        for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 32768;
        if (!r.play) return;
        const b = r.play.createBuffer(1, f.length, 24000); b.copyToChannel(f, 0);
        const src = r.play.createBufferSource(); src.buffer = b; src.connect(r.play.destination);
        r.nextT = Math.max(r.nextT, r.play.currentTime + 0.03); src.start(r.nextT); r.nextT += b.duration;
        r.sources.add(src); setPhase("speaking");
        src.onended = () => { r.sources.delete(src); r.last = Date.now(); if (!r.sources.size) setPhase(r.pending ? "thinking" : r.ending ? "closing" : "listening"); };
        return;
      }
      const e = JSON.parse(m.data);
      if (e.type === "ready") { setPhase("listening"); r.last = Date.now(); }
      else if (e.type === "heard") { append("user", e.text); r.last = Date.now(); }
      else if (e.type === "said") append("assistant", e.text);
      else if (e.type === "tool" && e.name === "ask_brain") { r.pending++; setPhase("thinking"); }
      else if (e.type === "brain") { r.pending = Math.max(0, r.pending - 1); r.last = Date.now(); }
      else if (e.type === "interrupted") { r.sources.forEach((x) => { try { x.stop(); } catch { /* done */ } }); r.sources.clear(); r.nextT = 0; s.current.said = ""; setPhase("listening"); }
      else if (e.type === "turn") { s.current.heard = ""; s.current.said = ""; r.last = Date.now(); }
      else if (e.type === "end") { r.ending = true; }
      else if (e.type === "error") { setErr(e.message); }
    };
    ws.onclose = () => { if (r.ws === ws) stop(); };
  }, [info, stop]);

  // No live voice (no Gemini key on this machine): the browser's own dictation, which stops by itself when
  // you stop talking; the text goes to the same brain.
  function dictate() {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) { setErr("Vocea live nu e pornită pe aparatul ăsta și browserul nu știe dictare. Scrie mai jos."); return; }
    const r = new SR();
    rec.current = r;
    r.lang = "ro-RO"; r.interimResults = true; r.continuous = false;
    const id = `d${++s.current.n}`;
    let final = "";
    setLive((l) => [...l, { id, role: "user", text: "…", channel: "voice" }]);
    r.onresult = (e: any) => {
      const t = Array.from(e.results).map((x: any) => x[0].transcript).join(" ");
      final = t;
      setLive((l) => l.map((m) => (m.id === id ? { ...m, text: t } : m)));
    };
    r.onend = async () => {
      rec.current = null; setPhase("off");
      if (!final.trim()) { setLive((l) => l.filter((m) => m.id !== id)); return; }
      setBusy(true);
      try {
        const res = await api.post<{ text: string }>("/api/chat", { text: final });
        setLive((l) => [...l, { id: `${id}r`, role: "assistant", text: res.text, channel: "voice" }]);
      } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
    };
    r.onerror = (e: any) => { if (e.error !== "no-speech" && e.error !== "aborted") setErr("Dictarea n-a mers: " + e.error); };
    r.start(); setPhase("listening");
  }

  // hang up by itself: quiet for idle_s (nobody talking, nothing playing, Claude not working), or after "gata"
  useEffect(() => {
    if (phase === "off" || phase === "connecting" || !s.current.ws) return;
    const idle = (info?.idle_s || 8) * 1000;
    const h = setInterval(() => {
      const r = s.current;
      if (playing() || r.pending) { setLeft(null); return; }
      const quiet = Date.now() - r.last;
      if (r.ending && quiet > 600) { stop(); return; }
      if (quiet > idle) { stop(); return; }
      setLeft(quiet > idle - 3000 ? Math.ceil((idle - quiet) / 1000) : null);
    }, 250);
    return () => clearInterval(h);
  }, [phase, info, stop]);

  useEffect(() => {
    if (!open) { stop(); setLive([]); return; }
    if (start === "voice" && info) startVoice();
    if (!info) return;
    else if (start === "text") setTimeout(() => input.current?.focus(), 50);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, info]);
  useEffect(() => () => stop(), [stop]);
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText("");
    const r = s.current;
    if (r.ws && r.ws.readyState === 1) { r.ws.send(JSON.stringify({ type: "text", text: t })); append("user", t); r.heard = ""; r.last = Date.now(); return; }
    setBusy(true);
    try { await api.post("/api/chat", { text: t }); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  async function photo(f: File) {
    const fd = new FormData(); fd.append("file", f); fd.append("text", text); setText(""); setBusy(true);
    try { await api.post("/api/chat/photo", fd); } finally { setBusy(false); }
  }

  if (!open) return null;
  const on = phase !== "off";
  const all = [...msgs, ...live];
  return (
    <div className="talk" role="dialog" aria-modal="true" aria-label="Vorbește cu Kairo">
      <div className="talk-top">
        <span className="mono faint talk-title">Conversație</span>
        <button className="btn icon ghost" aria-label="Închide" onClick={onClose}><Icon name="close" /></button>
      </div>

      <div className="talk-log" aria-live="polite">
        {all.length === 0 && <p className="muted talk-hint">Spune-i orice: „mâine vreau să termin site-ul”, „am dat 45 pe filament”, „am fost la sală”, „aprinde lumina”. Când termini, taci sau zi „gata”.</p>}
        {all.map((m) => (
          <div key={m.id} className={`msg ${m.role === "user" ? "user" : "assistant"}`}>
            {m.text}
            {m.meta?.buttons && (
              <div className="btns">{m.meta.buttons.flat().map((b) => (
                <button key={b.data} className="btn small" onClick={() => api.post("/api/chat/button", { data: b.data })}>{b.text}</button>
              ))}</div>
            )}
            {m.ts && <div className="meta">{hm(m.ts)}{m.channel === "voice" ? " · voce" : m.channel === "telegram" ? " · telegram" : m.channel === "jurnal" ? " · din jurnal" : ""}</div>}
          </div>
        ))}
        {busy && <div className="msg assistant"><span className="typing"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>

      <div className="talk-dock">
        {err && <div className="err">{err}</div>}
        {info && !info.ready && !err && <p className="talk-note">Pe aparatul ăsta folosesc dictarea browserului (fără cheia Gemini). Se oprește singură când taci.</p>}
        <div className="talk-stage">
          <button ref={level as never} className={`orb ${on ? "on" : ""} ${phase}`} aria-pressed={on}
            aria-label={on ? "Oprește conversația" : "Vorbește"} onClick={() => (on ? stop() : startVoice())}>
            <span className="orb-ring" /><Icon name={on ? "stop" : "mic"} size={28} />
          </button>
          <div className="talk-state">
            <div className="ph">{on ? PHASE_RO[phase] : "Apasă și vorbește"}</div>
            <div className="sub">{on ? (left != null ? `închid în ${left}…` : "taci câteva secunde sau zi „gata” ca să închei") : "se oprește singur când termini"}</div>
          </div>
        </div>
        <form onSubmit={send} className="talk-type">
          <button type="button" className="btn icon ghost" aria-label="Trimite o poză" onClick={() => file.current?.click()}><Icon name="camera" /></button>
          <input ref={file} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && photo(e.target.files[0])} />
          <input ref={input} className="input" placeholder="sau scrie…" value={text} onChange={(e) => setText(e.target.value)} enterKeyHint="send" />
          <button className="btn icon primary" aria-label="Trimite" disabled={!text.trim() || busy}><Icon name="send" /></button>
        </form>
      </div>
    </div>
  );
}
