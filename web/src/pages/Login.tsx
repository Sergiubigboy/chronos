import { useState } from "react";
import { PinPad } from "../components/PinPad";

export function Login({ name, onOk }: { name: string; onOk: () => void }) {
  const [err, setErr] = useState("");
  return (
    <div className="lock" style={{ minHeight: "100dvh" }}>
      <div>
        <div className="pill" style={{ letterSpacing: ".1em", textTransform: "uppercase" }}>
          <span style={{ display: "inline-block", width: 7, height: 7, borderRadius: 7, background: "var(--signal)", marginRight: 8 }} />{name}
        </div>
        <PinPad error={err} onSubmit={async (pin) => {
          const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin }) });
          if (r.ok) { onOk(); return true; }
          setErr("PIN greșit");
          return false;
        }} />
        <p className="faint" style={{ fontSize: 12.5, marginTop: 24 }}>Dispozitivul rămâne de încredere 90 de zile.</p>
      </div>
    </div>
  );
}
