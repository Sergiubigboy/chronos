import { useEffect, useState } from "react";

type Mark = { at: string; kind: "commitment" | "routine"; state?: string; title: string };

export function DayRail({ marks }: { marks: Mark[] }) {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const h = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(h); }, []);
  const pct = (h: number, m: number) => `${((h * 60 + m) / 1440) * 100}%`;
  const nowPct = pct(now.getHours(), now.getMinutes());
  return (
    <div className="rail" role="img" aria-label="Ziua de azi">
      <div className="base" />
      <div className="past" style={{ width: nowPct }} />
      {Array.from({ length: 25 }).map((_, h) => (
        <div key={h} className={`tick ${h % 6 === 0 ? "major" : ""}`} style={{ left: pct(h, 0) }} />
      ))}
      {[0, 6, 12, 18, 24].map((h) => <div key={h} className="hl" style={{ left: pct(h, 0) }}>{String(h).padStart(2, "0")}</div>)}
      {marks.map((m, i) => {
        const [h, mm] = m.at.split(":").map(Number);
        return <div key={i} title={`${m.at} ${m.title}`} className={`mark ${m.kind === "routine" ? "routine" : m.state || ""}`} style={{ left: pct(h, mm) }} />;
      })}
      <div className="now" style={{ left: nowPct }} />
    </div>
  );
}
