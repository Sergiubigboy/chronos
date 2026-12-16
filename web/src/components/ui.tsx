import { ReactNode, useEffect } from "react";
import { splitMoney } from "../lib/fmt";

export function Label({ idx, children, right }: { idx?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <div className="label">
      {idx && <span className="idx">{idx}</span>}
      <span>{children}</span>
      {right && <span className="right">{right}</span>}
    </div>
  );
}

export function Money({ minor, cur = "RON", sign = false, className = "" }: { minor: number; cur?: string; sign?: boolean; className?: string }) {
  const { neg, whole, cents } = splitMoney(minor);
  const s = neg ? "−" : sign && minor > 0 ? "+" : "";
  return (
    <span className={`amount num ${className}`}>
      {s}{whole}{cents !== "00" && <small>,{cents}</small>}<span className="unit">{cur === "EUR" ? "€" : "lei"}</span>
    </span>
  );
}

export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className="toggle" onClick={() => onChange(!on)} />;
}

export function Stepper({ value, onChange, min = 0, max = 99, step = 1, fmt }: {
  value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number; fmt?: (v: number) => string;
}) {
  const clamp = (v: number) => Math.max(min, Math.min(max, Math.round(v * 100) / 100));
  return (
    <div className="stepper">
      <button type="button" aria-label="mai puțin" onClick={() => onChange(clamp(value - step))}>−</button>
      <span className="v">{fmt ? fmt(value) : value}</span>
      <button type="button" aria-label="mai mult" onClick={() => onChange(clamp(value + step))}>+</button>
    </div>
  );
}

export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title}>
        <div className="grip" />
        <h3>{title}</h3>
        {children}
      </div>
    </>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
