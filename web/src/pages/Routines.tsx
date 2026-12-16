import { PointerEvent, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { todayIso } from "../lib/fmt";
import { toast } from "../lib/toast";
import { Empty, Label } from "../components/ui";

type Item = { kind: "routine" | "commitment"; id: number; name: string; start: string; end: string; state?: string; draggable: boolean; steps?: { at: string; label: string }[] };
type TL = { day: string; sunrise: string; sunset: string; items: Item[]; routines: { id: number; name: string; next_at: string; trigger: any }[] };
const H = 56; // px per hour
const toMin = (s: string) => { const [h, m] = s.split(":").map(Number); return h * 60 + m; };

export function Routines() {
  const [day, setDay] = useState(todayIso());
  const { data, reload } = useData<TL>(`/api/timeline?day=${day}`, ["tool", "routine", "commitment"]);
  const box = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<{ id: number; dy: number; y0: number } | null>(null);
  const [now, setNow] = useState(new Date());
  useEffect(() => { const h = setInterval(() => setNow(new Date()), 60000); return () => clearInterval(h); }, []);
  useEffect(() => {
    if (box.current && day === todayIso()) window.scrollTo({ top: Math.max(0, box.current.offsetTop + (now.getHours() - 2) * H - 80) });
  }, [data === null]);

  const shiftDays = (n: number) => { const d = new Date(day + "T12:00:00"); d.setDate(d.getDate() + n); setDay(d.toISOString().slice(0, 10)); };

  function down(e: PointerEvent, it: Item) {
    if (!it.draggable) return;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setDrag({ id: it.id, dy: 0, y0: e.clientY });
  }
  function move(e: PointerEvent) { if (drag) setDrag({ ...drag, dy: e.clientY - drag.y0 }); }
  async function up() {
    if (!drag) return;
    const minutes = Math.round((drag.dy / H) * 60 / 5) * 5;
    setDrag(null);
    if (minutes) { const r = await api.tool("routines_shift", { id: drag.id, minutes }); toast(r.message); reload(); }
  }

  const nowTop = ((now.getHours() * 60 + now.getMinutes()) / 60) * H;
  const cols: Item[][] = [];
  const vEnd = (x: Item) => Math.max(toMin(x.end), toMin(x.start) + (34 / H) * 60 + 2);
  const overlaps = (a: Item, b: Item) => toMin(a.start) < vEnd(b) && toMin(b.start) < vEnd(a);
  // an item stretches right over every following column that has nothing next to it
  const span = (it: Item, ci: number) => {
    let n = 1;
    while (ci + n < cols.length && !cols[ci + n].some((o) => overlaps(o, it))) n++;
    return n;
  };
  (data?.items || []).forEach((it) => {
    const col = cols.find((c) => vEnd(c[c.length - 1]) <= toMin(it.start));
    col ? col.push(it) : cols.push([it]);
  });

  return (
    <>
      <div className="topbar"><h1>Rutine</h1>
        <div className="actions">
          <button className="btn icon small" aria-label="Ziua anterioară" onClick={() => shiftDays(-1)}>‹</button>
          <span className="pill" style={{ alignSelf: "center" }}>{day === todayIso() ? "azi" : day}</span>
          <button className="btn icon small" aria-label="Ziua următoare" onClick={() => shiftDays(1)}>›</button>
        </div>
      </div>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>Rutinele se creează vorbind: „mâine mă trezesc la 7, fă-mi trezirea obișnuită”. Aici le muți trăgând de ele.</p>

      <div className="tl" ref={box} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
        {Array.from({ length: 24 }).map((_, h) => <div className="tl-hour" key={h}><span>{String(h).padStart(2, "0")}:00</span></div>)}
        {day === todayIso() && <div className="tl-now" style={{ top: nowTop }} />}
        {data && [["răsărit", data.sunrise], ["apus", data.sunset]].map(([l, t]) => (
          <div key={l} className="tl-sun" style={{ top: (toMin(t) / 60) * H }}><span>{l} {t}</span></div>
        ))}
        {cols.map((col, ci) => col.map((it) => {
          const top = (toMin(it.start) / 60) * H + (drag?.id === it.id && it.kind === "routine" ? drag.dy : 0);
          const height = Math.max(34, ((toMin(it.end) - toMin(it.start)) / 60) * H);
          const tall = height >= 52;
          const w = 100 / cols.length;
          const sw = w * span(it, ci);
          return (
            <div key={`${it.kind}${it.id}`} className={`tl-item ${it.kind} ${it.state || ""} ${drag?.id === it.id ? "dragging" : ""}`}
              style={{ top, height, left: `calc(10px + ${ci * w}%)`, right: "auto", width: `calc(${sw}% - 12px)`, cursor: it.draggable ? "grab" : "default" }}
              onPointerDown={(e) => down(e, it)}>
              {tall ? (<>
                <div className="tt">{it.start}{it.end !== it.start ? `–${it.end}` : ""}</div>
                <div style={{ fontWeight: 500 }} className="t">{it.name}</div>
              </>) : (
                <div className="t" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}><span className="tt">{it.start}</span>{"  "}<span style={{ fontWeight: 500 }}>{it.name}</span></div>
              )}
              {it.steps && height > 84 && <div className="faint" style={{ fontSize: 11.5 }}>{it.steps.map((s) => s.label).join(" → ")}</div>}
            </div>
          );
        }))}
      </div>

      <section className="section">
        <Label idx="01">Toate rutinele</Label>
        <div className="rows">
          {data?.routines.map((r) => (
            <div className="row" key={r.id}>
              <div className="grow"><div className="t">{r.name}</div>
                <div className="sub">{r.next_at ? `următoarea: ${r.next_at.slice(0, 16).replace("T", " ")}` : triggerText(r.trigger)}</div></div>
              <button className="btn small" onClick={async () => { const x = await api.tool("routines_run", { id: r.id, simulate: true }); toast(x.message); }}>Testează</button>
              <button className="btn small ghost" onClick={async () => { const x = await api.tool("routines_delete", { id: r.id }); toast(x.message); reload(); }}>Oprește</button>
            </div>
          ))}
          {!data?.routines.length && <Empty>Nicio rutină încă.</Empty>}
        </div>
      </section>
    </>
  );
}

function triggerText(t: any) {
  return ({ presence: t.state === "arrive" ? "când ajungi la birou" : "când pleci de la birou", commitment: `când un angajament e ${t.event === "done" ? "făcut" : "ratat"}`, message: `când scrii „${t.contains}”` } as any)[t.type] || t.type;
}
