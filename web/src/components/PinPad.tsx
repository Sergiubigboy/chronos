import { useEffect, useState } from "react";

export function PinPad({ onSubmit, error, length = 4 }: { onSubmit: (pin: string) => Promise<boolean>; error?: string; length?: number }) {
  const [pin, setPin] = useState("");
  const [shake, setShake] = useState(false);
  useEffect(() => {
    if (pin.length !== length) return;
    onSubmit(pin).then((ok) => { if (!ok) { setShake(true); setTimeout(() => { setShake(false); setPin(""); }, 400); } });
  }, [pin, length, onSubmit]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (/^\d$/.test(e.key)) setPin((p) => (p + e.key).slice(0, length));
      if (e.key === "Backspace") setPin((p) => p.slice(0, -1));
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [length]);
  return (
    <div>
      <div className="pin" style={shake ? { transform: "translateX(6px)", transition: "transform 80ms" } : undefined} aria-label={`${pin.length} din ${length} cifre`}>
        {Array.from({ length }).map((_, i) => <i key={i} className={i < pin.length ? "on" : ""} />)}
      </div>
      {error && <div className="err center">{error}</div>}
      <div className="pad">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "⌫"].map((d, i) =>
          d === "" ? <span key={i} /> :
            <button key={i} aria-label={d === "⌫" ? "Șterge" : d} onClick={() => setPin((p) => (d === "⌫" ? p.slice(0, -1) : (p + d).slice(0, length)))}>{d}</button>)}
      </div>
    </div>
  );
}
