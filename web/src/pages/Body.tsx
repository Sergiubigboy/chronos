import { useData } from "../lib/live";
import { hm, shortDate } from "../lib/fmt";
import { Spark } from "../components/Spark";
import { Empty, Label } from "../components/ui";

type B = { weights: { date: string; grams: number }[]; gym: { date: string; kind: string }[]; goal_kg?: number;
  food: { kcal_mid: number; target: number; pct: number; list: { id: number; ts: string; description: string; kcal_low: number; kcal_high: number }[] } };

export function Body() {
  const { data } = useData<B>("/api/health/overview");
  if (!data) return <div className="topbar"><h1>Corp</h1></div>;
  const last = data.weights[data.weights.length - 1];
  const week = data.gym.filter((g) => (Date.now() - new Date(g.date).getTime()) / 864e5 < 7).length;
  return (
    <>
      <div className="topbar"><h1>Corp</h1></div>
      <p className="muted" style={{ marginTop: 0, fontSize: 14 }}>Totul se notează vorbind: o poză cu mâncarea pe Telegram, „cântăresc 73,4”, „am fost la sală”.</p>
      <section className="section">
        <Label idx="01">Mâncare azi</Label>
        <div className="big-num">{data.food.kcal_mid}<span className="faint" style={{ fontSize: 16 }}> / {data.food.target} kcal</span></div>
        <div className="bar"><i style={{ width: `${Math.min(100, data.food.pct)}%` }} /></div>
        <div className="rows mt">
          {data.food.list.map((m) => (
            <div className="row" key={m.id}><span className="meta faint">{hm(m.ts)}</span><div className="grow t">{m.description}</div><span className="meta">{m.kcal_low}–{m.kcal_high}</span></div>
          ))}
          {!data.food.list.length && <Empty>Nimic notat azi.</Empty>}
        </div>
      </section>
      <section className="section">
        <Label idx="02" right={data.goal_kg ? `țintă ${data.goal_kg} kg` : undefined}>Greutate</Label>
        {last ? (<>
          <div className="big-num">{(last.grams / 1000).toFixed(1)}<span className="faint" style={{ fontSize: 16 }}> kg · {shortDate(last.date)}</span></div>
          <Spark values={data.weights.map((w) => w.grams)} />
        </>) : <Empty>Nicio greutate notată.</Empty>}
      </section>
      <section className="section">
        <Label idx="03">Sală</Label>
        <div className="row"><div className="grow">Ultimele 7 zile</div><span className="meta">{week}×</span></div>
        {data.gym.slice(0, 6).map((g, i) => <div className="row" key={i}><span className="meta faint">{shortDate(g.date)}</span><div className="grow">{g.kind}</div></div>)}
      </section>
    </>
  );
}
