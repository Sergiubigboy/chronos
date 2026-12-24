import { ReactNode, useEffect, useRef } from "react";
import { ApiError } from "../lib/api";
import { splitMoney } from "../lib/fmt";
import { Icon } from "./Icon";

export function Section({ title, right, children, className = "" }: { title?: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`section ${className}`}>
      {title && <div className="section-head"><h2>{title}</h2>{right && <span className="right">{right}</span>}</div>}
      {children}
    </section>
  );
}

export function PageHead({ title, back, sub, children }: { title: string; back?: { label: string; go: () => void }; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-head">
      {back && <button className="back" onClick={back.go}><Icon name="back" size={20} />{back.label}</button>}
      <div className="page-title"><h1>{title}</h1>{children && <div className="actions">{children}</div>}</div>
      {sub && <p className="lede">{sub}</p>}
    </header>
  );
}

export function Money({ minor, cur = "RON", sign = false, round = false }: { minor: number; cur?: string; sign?: boolean; round?: boolean }) {
  const { neg, whole, cents } = splitMoney(round ? Math.round(minor / 100) * 100 : minor);
  return (
    <span className="money">
      {neg ? "−" : sign && minor > 0 ? "+" : ""}{whole}{cents !== "00" && <small>,{cents}</small>}<span className="unit">{cur === "EUR" ? "€" : "lei"}</span>
    </span>
  );
}

export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className="toggle" onClick={() => onChange(!on)} />;
}

export function Stepper({ value, onChange, min = 0, max = 99, step = 1, fmt, label }: {
  value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number; fmt?: (v: number) => string; label: string;
}) {
  const to = (v: number) => onChange(Math.max(min, Math.min(max, Math.round(v * 100) / 100)));
  return (
    <div className="stepper" role="group" aria-label={label}>
      <button type="button" aria-label="Mai puțin" disabled={value <= min} onClick={() => to(value - step)}>−</button>
      <output>{fmt ? fmt(value) : value}</output>
      <button type="button" aria-label="Mai mult" disabled={value >= max} onClick={() => to(value + step)}>+</button>
    </div>
  );
}

export function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, l]) => <button type="button" key={v} aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>)}
    </div>
  );
}

/** The browser's own dialog: it keeps the focus inside, closes with Escape and gives the focus back. */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const downOn = useRef<EventTarget | null>(null);
  useEffect(() => {
    const d = ref.current;
    if (open && d && !d.open) d.showModal();
  }, [open]);
  if (!open) return null;
  return (
    <dialog ref={ref} className="sheet" aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}
      onPointerDown={(e) => { downOn.current = e.target; }}
      onClick={(e) => { if (e.target === ref.current && downOn.current === ref.current) onClose(); }}>
      <div className="sheet-in">
        <div className="sheet-head"><h3>{title}</h3><button className="icon-btn" aria-label="Închide" onClick={onClose}><Icon name="close" size={20} /></button></div>
        {children}
      </div>
    </dialog>
  );
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;

/** What a page shows before its data is there: quiet placeholders, or what went wrong and a way to try again. */
export function Waiting({ error, retry, title }: { error: ApiError | null; retry: () => void; title?: string }) {
  return (
    <>
      {title && <PageHead title={title} />}
      {error ? (
        <div className="problem" role="alert"><p>{error.message}</p><button className="btn" onClick={retry}>Încearcă din nou</button></div>
      ) : <div className="skeleton" aria-label="Se încarcă"><i /><i /><i /><i /></div>}
    </>
  );
}
