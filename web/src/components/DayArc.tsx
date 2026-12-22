import { useLayoutEffect, useRef, useState } from "react";
import { minutesOf } from "../lib/fmt";
import type { Plan } from "./Plan";

/* The day as light: the sun's real path over the day at home. The height of the curve at any minute is the sun's
   height (cos of the hour angle), the horizon is where it rises and sets, so the bright part grows and shrinks with
   the seasons. Plans sit on the path as beads; the disc is now. */

const DAY = 1440;

export function DayArc({ items, sunrise, sunset, now, onPick }: { items: Plan[]; sunrise: string; sunset: string; now: Date; onPick: (p: Plan) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = box.current!;
    setW(el.clientWidth);
    const o = new ResizeObserver(() => setW(el.clientWidth));
    o.observe(el);
    return () => o.disconnect();
  }, []);

  const h = w > 560 ? 232 : 206;
  const wide = window.innerWidth >= 900; // beside the menu the ground fades out; on the phone it runs edge to edge
  const top = 50, bottom = h - 34, pad = 14;
  const up = minutesOf(sunrise), down = minutesOf(sunset);
  const noon = (up + down) / 2;
  const height = (t: number) => Math.cos((2 * Math.PI * (t - noon)) / DAY);
  const x = (t: number) => pad + (t / DAY) * (w - 2 * pad);
  const yOf = (v: number) => (top + bottom) / 2 - (v * (bottom - top)) / 2;
  const y = (t: number) => yOf(height(t));
  const ground = yOf(height(up));
  const path = (a: number, b: number) => {
    let d = "";
    for (let t = a; t < b; t += 12) d += `${d ? "L" : "M"}${x(t).toFixed(1)},${y(t).toFixed(1)}`;
    return b > a ? `${d}${d ? "L" : "M"}${x(b).toFixed(1)},${y(b).toFixed(1)}` : "";
  };
  const t = now.getHours() * 60 + now.getMinutes();
  const day = t >= up && t < down;
  const lit = Math.min(t, down);
  const nx = x(t), ny = y(t);

  // beads that would touch each other or the disc are stacked upwards, and the hour stands above them all
  const placed: { p: Plan; bx: number; by: number }[] = [];
  for (const p of items.filter((i) => i.time)) {
    const m = minutesOf(p.time!), bx = x(m);
    let by = y(m);
    while (Math.hypot(nx - bx, ny - by) < 18 || placed.some((q) => Math.hypot(q.bx - bx, q.by - by) < 15)) by -= 3;
    placed.push({ p, bx, by });
  }
  const crown = Math.min(ny - 22, ...placed.filter((q) => Math.abs(q.bx - nx) < 30 && q.by < ny).map((q) => q.by - 13));
  const covered = (from: number, to: number) => Math.abs(crown - (ground - 7)) < 17 && nx + 24 > from && nx - 24 < to;
  const left = items.filter((p) => p.mine && ["planned", "active", "postponed"].includes(p.state)).length;

  return (
    <div className="arc" ref={box} style={{ height: h }}>
      {w > 0 && (
        <svg width={w} height={h} role="img" aria-label={`Ziua: răsărit la ${sunrise}, apus la ${sunset}, acum ${now.toTimeString().slice(0, 5)}, ${left} planuri deschise`}>
          <defs>
            <linearGradient id="arc-day" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--sun)" stopOpacity=".5" /><stop offset="1" stopColor="var(--sun)" stopOpacity=".06" /></linearGradient>
            <linearGradient id="arc-ground" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--ground)" /><stop offset="1" stopColor="var(--ground)" stopOpacity="0" /></linearGradient>
            <linearGradient id="arc-sides"><stop offset="0" stopColor={wide ? "#000" : "#fff"} /><stop offset=".12" stopColor="#fff" /><stop offset=".88" stopColor="#fff" /><stop offset="1" stopColor={wide ? "#000" : "#fff"} /></linearGradient>
            <mask id="arc-fade" maskUnits="userSpaceOnUse" x="0" y="0" width={w} height={h}><rect width={w} height={h} fill="url(#arc-sides)" /></mask>
          </defs>
          <g mask="url(#arc-fade)">
            <rect x="0" y={ground} width={w} height={h - ground} fill="url(#arc-ground)" />
            <line x1="0" x2={w} y1={ground} y2={ground} className="horizon" />
          </g>
          {t > up && <path d={`${path(up, lit)}L${x(lit)},${ground}L${x(up)},${ground}Z`} fill="url(#arc-day)" />}
          <path d={path(0, DAY)} className="way" />
          <path d={path(up, down)} className="way sunny" />
          {t > up && <path d={path(up, lit)} className="way passed" />}
          {!covered(x(up) - 46, x(up)) && <text x={x(up) - 9} y={ground - 7} textAnchor="end" className="sun-time">{sunrise}</text>}
          {!covered(x(down), x(down) + 46) && <text x={x(down) + 9} y={ground - 7} className="sun-time">{sunset}</text>}
          {[0, 6, 12, 18, 24].map((k) => <text key={k} x={x(k * 60)} y={h - 8} className="hour" textAnchor={k === 0 ? "start" : k === 24 ? "end" : "middle"} dx={k === 0 ? -pad + 2 : k === 24 ? pad - 2 : 0}>{k}</text>)}
          {placed.map(({ p, bx, by }) => (
            <g key={p.id} className={`bead ${p.mine ? p.state : "kairo"}`} onClick={() => onPick(p)} transform={`translate(${bx.toFixed(1)} ${by.toFixed(1)})`}>
              <title>{`${p.time} ${p.title}`}</title>
              <circle r="17" className="hit" />
              <circle r={p.mine ? 6 : 3.5} className="dot" />
              {p.state === "done" && p.mine ? <path d="M-2.6 .2 -.7 2 2.7 -1.7" className="tick" /> : null}
            </g>
          ))}
          <g className="nowmark" transform={`translate(${nx.toFixed(1)} ${ny.toFixed(1)})`}>
            {day ? <><circle r="21" className="glow" /><circle r="10" className="sun" /></>
              : <><circle r="10" className="sky" /><path d="M4.6 -8.6A10 10 0 1 0 9.4 3.6 8 8 0 0 1 4.6 -8.6Z" className="moon" /></>}
            <text y={crown - ny} className="now-time" textAnchor={nx < 40 ? "start" : nx > w - 40 ? "end" : "middle"} dx={nx < 40 ? -10 : nx > w - 40 ? 10 : 0}>{now.toTimeString().slice(0, 5)}</text>
          </g>
        </svg>
      )}
    </div>
  );
}
