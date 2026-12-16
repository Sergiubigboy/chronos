export function Spark({ values, height = 64 }: { values: number[]; height?: number }) {
  if (values.length < 2) return null;
  const w = 600, h = height, pad = 4;
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - pad - ((v - min) / span) * (h - pad * 2)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const last = pts[pts.length - 1];
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label="Evoluția soldului, 90 de zile">
      <path d={`${d}L${w},${h}L0,${h}Z`} fill="var(--bg-2)" />
      <path d={d} fill="none" stroke="var(--muted)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      <circle cx={last[0]} cy={last[1]} r="3.5" fill="var(--signal)" />
    </svg>
  );
}
