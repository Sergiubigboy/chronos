import { PointerEvent, useLayoutEffect, useRef, useState } from "react";
import { shortDate } from "../lib/fmt";

/** One line over time that answers "how much, when": touch or hover it to read any day. */
export function Chart({ points, height = 132, value, label }: {
  points: { date: string; v: number }[]; height?: number; value: (v: number) => React.ReactNode; label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = box.current!;
    setW(el.clientWidth);
    const o = new ResizeObserver(() => setW(el.clientWidth));
    o.observe(el);
    return () => o.disconnect();
  }, []);
  if (points.length < 2) return null;
  const n = points.length, i = at ?? n - 1;
  const vs = points.map((p) => p.v);
  const lo = Math.min(...vs), hi = Math.max(...vs), span = hi - lo || 1;
  const t0 = Date.parse(points[0].date), t1 = Date.parse(points[n - 1].date) || t0 + 1;
  const x = (k: number) => 5 + ((Date.parse(points[k].date) - t0) / (t1 - t0 || 1)) * (w - 10);
  const y = (v: number) => 8 + (1 - (v - lo) / span) * (height - 16);
  const line = points.map((p, k) => `${k ? "L" : "M"}${x(k).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  const pick = (e: PointerEvent) => {
    const px = e.clientX - box.current!.getBoundingClientRect().left;
    let best = 0;
    for (let k = 1; k < n; k++) if (Math.abs(x(k) - px) < Math.abs(x(best) - px)) best = k;
    setAt(best);
  };
  return (
    <figure className="chart">
      <figcaption><span>{label}</span><span className="read">{at === null ? "acum" : shortDate(points[i].date)} <b>{value(points[i].v)}</b></span></figcaption>
      <div ref={box} style={{ height }} onPointerDown={pick} onPointerMove={pick} onPointerLeave={() => setAt(null)} onPointerUp={(e) => e.pointerType !== "mouse" && setAt(null)} onPointerCancel={() => setAt(null)}>
        {w > 0 && (
          <svg width={w} height={height} role="img" aria-label={`${label}, din ${shortDate(points[0].date)} până în ${shortDate(points[n - 1].date)}`}>
            <path d={`${line}L${x(n - 1)},${height}L${x(0)},${height}Z`} className="area" />
            <path d={line} className="line" />
            {at !== null && <line x1={x(i)} x2={x(i)} y1="0" y2={height} className="cross" />}
            <circle cx={x(i)} cy={y(points[i].v)} r="4.5" className="end" />
          </svg>
        )}
      </div>
      <div className="axis"><span>{shortDate(points[0].date)}</span><span>{shortDate(points[n - 1].date)}</span></div>
    </figure>
  );
}
