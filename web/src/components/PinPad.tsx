import { useEffect, useRef, useState } from "react";

/** Digits only. Submits by itself at the right length; `onSubmit` returns what went wrong, or null. */
export function PinPad({ onSubmit, length = 4 }: { onSubmit: (pin: string) => Promise<string | null>; length?: number }) {
  const [pin, setPin] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = useRef(onSubmit);
  submit.current = onSubmit;
  useEffect(() => {
    if (pin.length !== length) return;
    let gone = false;
    setBusy(true);
    submit.current(pin).then((e) => { if (gone) return; setBusy(false); if (e) { setErr(e); setPin(""); } });
    return () => { gone = true; };
  }, [pin, length]);
  const press = (d: string) => { if (busy) return; setErr(""); setPin((p) => (d === "del" ? p.slice(0, -1) : (p + d).slice(0, length))); };
  const live = useRef(press);
  live.current = press;
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (/^\d$/.test(e.key)) live.current(e.key);
      if (e.key === "Backspace") live.current("del");
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  return (
    <div className="pinpad">
      <div className={`pin ${err ? "wrong" : ""} ${busy ? "busy" : ""}`} role="status" aria-label={`${pin.length} din ${length} cifre`}>
        {Array.from({ length }).map((_, i) => <i key={i} className={i < pin.length ? "on" : ""} />)}
      </div>
      <p className="err" role="alert">{err}</p>
      <div className="pad">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "del"].map((d, i) => d === "" ? <span key={i} />
          : <button key={i} type="button" aria-label={d === "del" ? "Șterge" : d} onClick={() => press(d)}>{d === "del" ? "⌫" : d}</button>)}
      </div>
    </div>
  );
}
