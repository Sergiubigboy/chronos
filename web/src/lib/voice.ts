import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/* The live voice line (Gemini Live through the core), or the browser's own dictation where there is no key.
   Hangs up by itself after a few quiet seconds or when he says "gata". */

export type Phase = "off" | "connecting" | "listening" | "speaking" | "thinking" | "closing";
export type Line = { id: string; role: "user" | "assistant"; text: string };
export type VoiceInfo = { ready: boolean; idle_s: number; brain: string; default: string };

const WORKLET = `class Cap extends AudioWorkletProcessor{constructor(o){super();this.r=o.processorOptions.ratio;this.buf=[];this.acc=0}
process(i){const ch=i[0][0];if(!ch)return true;let peak=0;for(let k=0;k<ch.length;k++){this.acc+=1;if(this.acc>=this.r){this.acc-=this.r;
const v=Math.max(-1,Math.min(1,ch[k]));this.buf.push(v<0?v*32768:v*32767)}peak=Math.max(peak,Math.abs(ch[k]))}
if(this.buf.length>=1600){this.port.postMessage({pcm:Int16Array.from(this.buf).buffer,peak});this.buf=[]}return true}}
registerProcessor("cap",Cap)`;
const VOICE_THRESHOLD = 0.06; // mic peak above this counts as "he's talking"

export function useVoice() {
  const [phase, setPhase] = useState<Phase>("off");
  const [lines, setLines] = useState<Line[]>([]);
  const [left, setLeft] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<VoiceInfo | null>(null);
  const level = useRef<HTMLElement | null>(null);
  const dictation = useRef<any>(null);
  const turn = useRef(0); // bumped by stop(): whatever was still starting gives up
  const s = useRef({
    ws: null as WebSocket | null, cap: null as AudioContext | null, play: null as AudioContext | null, stream: null as MediaStream | null,
    nextT: 0, sources: new Set<AudioBufferSourceNode>(), last: 0, pending: 0, ending: false, heard: "", said: "", n: 0,
  });

  // asked for early, so a tap on the button can start listening at once
  const loadInfo = useCallback(async () => {
    try { const i = await api.get<VoiceInfo>("/api/voice/models"); setInfo(i); return i; }
    catch { return { ready: false, idle_s: 8, brain: "offline", default: "" }; }
  }, []);
  useEffect(() => { loadInfo(); }, [loadInfo]);

  /** The server writes finished turns into the conversation; the live copies step aside once those have arrived. */
  const settle = useCallback((ms: number) => {
    const upTo = s.current.n;
    setTimeout(() => setLines((l) => l.filter((m) => Number(m.id.slice(1)) > upTo)), ms);
  }, []);

  const stop = useCallback(() => {
    turn.current++;
    try { dictation.current?.stop(); } catch { /* not running */ }
    const r = s.current;
    const w = r.ws; r.ws = null;
    if (w && w.readyState <= WebSocket.OPEN) w.close();
    if (w) settle(1200);
    r.sources.forEach((x) => { try { x.stop(); } catch { /* done */ } }); r.sources.clear();
    r.stream?.getTracks().forEach((t) => t.stop());
    r.cap?.close().catch(() => {}); r.play?.close().catch(() => {});
    r.stream = null; r.cap = null; r.play = null; r.pending = 0; r.ending = false; r.heard = ""; r.said = "";
    setPhase("off"); setLeft(null);
    level.current?.style.setProperty("--lvl", "0");
  }, [settle]);
  useEffect(() => () => stop(), [stop]);

  const append = useCallback((role: Line["role"], chunk: string) => {
    const r = s.current;
    const key = role === "user" ? "heard" : "said";
    r[role === "user" ? "said" : "heard"] = "";
    if (!r[key]) { const id = r[key] = `v${++r.n}`; setLines((l) => [...l, { id, role, text: chunk }]); }
    else { const id = r[key]; setLines((l) => l.map((m) => (m.id === id ? { ...m, text: m.text + chunk } : m))); }
  }, []);

  // No live voice on this machine: the browser listens, stops when he stops, and the text goes to the same brain.
  const dictate = useCallback((onText: (t: string) => Promise<void>) => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) { setError("Vocea nu e pornită pe Kairo, iar browserul ăsta nu știe să asculte. Scrie-i mai jos."); return; }
    const r = new SR();
    dictation.current = r;
    r.lang = "ro-RO"; r.interimResults = true; r.continuous = false;
    const id = `d${++s.current.n}`;
    let heard = "";
    r.onresult = (e: any) => {
      heard = Array.from(e.results).map((x: any) => x[0].transcript).join(" ");
      setLines((l) => (l.some((m) => m.id === id) ? l.map((m) => (m.id === id ? { ...m, text: heard } : m)) : [...l, { id, role: "user", text: heard }]));
    };
    r.onend = async () => {
      dictation.current = null; setPhase("off");
      setLines((l) => l.filter((m) => m.id !== id)); // the sent message comes back through the conversation
      if (heard.trim()) await onText(heard.trim());
    };
    r.onerror = (e: any) => {
      if (e.error === "not-allowed") setError("N-am acces la microfon. Dă-i voie din setările browserului.");
      else if (e.error !== "no-speech" && e.error !== "aborted") setError(`Dictarea n-a mers (${e.error}).`);
    };
    r.start(); setPhase("listening");
  }, []);

  const start = useCallback(async (onText: (t: string) => Promise<void>) => {
    if (s.current.ws || s.current.stream || dictation.current) return;
    setError(null);
    const me = ++turn.current;
    const gone = () => me !== turn.current;
    const i = info || await loadInfo();
    if (gone()) return;
    if (!i.ready) { dictate(onText); return; }
    const r = s.current;
    setPhase("connecting");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch {
      if (!gone()) { setPhase("off"); setError(window.isSecureContext ? "N-am acces la microfon. Dă-i voie din setările browserului." : "Microfonul merge doar pe o adresă sigură (https)."); }
      return;
    }
    if (gone()) { stream.getTracks().forEach((t) => t.stop()); return; } // closed while the permission was asked
    r.stream = stream;
    r.cap = new AudioContext(); r.play = new AudioContext({ sampleRate: 24000 }); r.nextT = 0;
    r.cap.resume().catch(() => {}); r.play.resume().catch(() => {});
    const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
    try { await r.cap.audioWorklet.addModule(url); }
    catch { if (!gone()) { stop(); setError("Browserul ăsta nu poate trimite sunetul. Scrie-i mai jos."); } return; }
    finally { URL.revokeObjectURL(url); }
    if (gone() || !r.cap) return;
    const node = new AudioWorkletNode(r.cap, "cap", { processorOptions: { ratio: r.cap.sampleRate / 16000 } });
    r.cap.createMediaStreamSource(stream).connect(node);
    r.last = Date.now();
    node.port.onmessage = (e) => {
      level.current?.style.setProperty("--lvl", Math.min(1, e.data.peak * 3).toFixed(2));
      if (e.data.peak > VOICE_THRESHOLD) r.last = Date.now();
      if (r.ws?.readyState === WebSocket.OPEN) r.ws.send(e.data.pcm);
    };
    const model = localStorage.getItem("kairo.voiceModel") || "";
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/voice/live${model ? `?model=${encodeURIComponent(model)}` : ""}`);
    ws.binaryType = "arraybuffer"; r.ws = ws;
    const hush = () => { r.sources.forEach((x) => { try { x.stop(); } catch { /* done */ } }); r.sources.clear(); r.nextT = 0; };
    ws.onmessage = (m) => {
      if (r.ws !== ws) return;
      if (typeof m.data !== "string") {
        if (!r.play) return;
        const pcm = new Int16Array(m.data), f = new Float32Array(pcm.length);
        for (let k = 0; k < pcm.length; k++) f[k] = pcm[k] / 32768;
        const b = r.play.createBuffer(1, f.length, 24000); b.copyToChannel(f, 0);
        const src = r.play.createBufferSource(); src.buffer = b; src.connect(r.play.destination);
        r.nextT = Math.max(r.nextT, r.play.currentTime + 0.03); src.start(r.nextT); r.nextT += b.duration;
        r.sources.add(src); setPhase("speaking");
        src.onended = () => {
          r.sources.delete(src); r.last = Date.now();
          if (r.ws === ws && !r.sources.size) setPhase(r.pending ? "thinking" : r.ending ? "closing" : "listening");
        };
        return;
      }
      const e = JSON.parse(m.data);
      if (e.type === "ready") { setPhase("listening"); r.last = Date.now(); }
      else if (e.type === "heard") { append("user", e.text); r.last = Date.now(); }
      else if (e.type === "said") append("assistant", e.text);
      else if (e.type === "tool" && e.name === "ask_brain") { r.pending++; setPhase("thinking"); }
      else if (e.type === "brain") { r.pending = Math.max(0, r.pending - 1); r.last = Date.now(); if (!r.pending && !r.sources.size) setPhase("listening"); }
      else if (e.type === "interrupted") { hush(); r.said = ""; settle(400); setPhase("listening"); }
      else if (e.type === "turn") { r.heard = ""; r.said = ""; r.last = Date.now(); settle(400); }
      else if (e.type === "end") r.ending = true;
      else if (e.type === "error") setError(e.message);
    };
    ws.onclose = () => { if (r.ws === ws) { if (!r.ending && r.last === 0) setError("Legătura de voce s-a închis."); stop(); } };
  }, [info, loadInfo, dictate, append, settle, stop]);

  /** Text typed while the line is open goes into the same spoken conversation. */
  const say = useCallback((t: string) => {
    const r = s.current;
    if (r.ws?.readyState !== WebSocket.OPEN) return false;
    r.ws.send(JSON.stringify({ type: "text", text: t }));
    append("user", t); r.heard = ""; r.last = Date.now();
    return true;
  }, [append]);

  // hang up by itself: quiet for idle_s (nobody talking, nothing playing, Claude not working), or after "gata"
  useEffect(() => {
    if (phase === "off" || phase === "connecting" || !s.current.ws) return;
    const idle = (info?.idle_s || 8) * 1000;
    const h = setInterval(() => {
      const r = s.current;
      if (r.sources.size || r.pending) { setLeft(null); return; }
      const quiet = Date.now() - r.last;
      if ((r.ending && quiet > 600) || quiet > idle) { stop(); return; }
      setLeft(quiet > idle - 3000 ? Math.ceil((idle - quiet) / 1000) : null);
    }, 250);
    return () => clearInterval(h);
  }, [phase, info, stop]);

  return { phase, lines, left, error, info, level, start, stop, say, setError, clear: useCallback(() => setLines([]), []) };
}
