import { useEffect, useState } from "react";
import { act } from "../lib/api";
import { useData } from "../lib/live";
import { cap } from "../lib/fmt";
import { go } from "../lib/nav";
import { Icon } from "../components/Icon";
import { PageHead, Section, Seg, Toggle, Waiting } from "../components/ui";

type S = { lights: { on: boolean; bri: number; rgb: number[] }; music: { state: string | null; title?: string | null; volume?: number | null };
  ac: { state: string | null; target?: number | null; current?: number | null }; presence: boolean | null;
  weather: { temp: number | null; desc: string | null; max: number | null; min: number | null; rain_pct: number | null; sunrise: string | null; sunset: string | null };
  scenes: string[]; simulated: { wled: boolean; ha: boolean } };
const SWATCH: [string, string][] = [["cald", "#ffaa5a"], ["alb", "#fff6ea"], ["roșu", "#ff3b1f"], ["portocaliu", "#ff7a1a"], ["verde", "#3bd47a"], ["albastru", "#2f6bff"], ["mov", "#9a4dff"]];
type AcMode = "off" | "heat" | "cool" | "auto";

export function House() {
  const { data, error, reload } = useData<S>("/api/home", ["tool", "plan", "presence"]);
  const [bri, setBri] = useState(50);
  const [query, setQuery] = useState("");
  useEffect(() => { if (data) setBri(Math.max(1, Math.round(data.lights.bri / 2.55))); }, [data?.lights.bri]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (name: string, args: Record<string, unknown>) => { await act(name, args); reload(); };
  const back = { label: "Tu", go: () => go("tu") };
  if (!data) return <><PageHead title="Casă" back={back} /><Waiting error={error} retry={reload} /></>;
  const w = data.weather, ac = data.ac, sim = data.simulated;
  const glow = data.lights.on ? `rgb(${data.lights.rgb.join(" ")})` : undefined;
  const target = ac.target || 22;
  return (
    <>
      <PageHead title="Casă" back={back} sub={w.temp === null ? "Nu știu vremea acum." : `Afară ${w.temp}°, ${w.desc}. Azi între ${w.min}° și ${w.max}°${w.rain_pct && w.rain_pct >= 30 ? `, ${w.rain_pct}% ploaie` : ""}.`} />
      {(sim.wled || sim.ha) && <p className="note">{sim.wled && sim.ha ? "Luminile, muzica și aerul nu sunt conectate încă, aici doar se simulează." : sim.wled ? "Luminile nu sunt conectate încă, aici doar se simulează." : "Muzica și aerul nu sunt conectate încă, aici doar se simulează."}</p>}

      <Section title="Lumină" right={<Toggle label="Lumina" on={!!data.lights.on} onChange={(v) => run("home_lights", { on: v })} />}>
        <label className="slider" style={{ ["--glow" as string]: glow, ["--at" as string]: `${bri}%` }}>
          <input type="range" min={1} max={100} value={bri} aria-label="Luminozitate" onChange={(e) => setBri(+e.target.value)}
            onPointerUp={() => run("home_lights", { brightness: bri })} onKeyUp={() => run("home_lights", { brightness: bri })} /><output>{bri}%</output></label>
        <div className="swatches">{SWATCH.map(([n, c]) => <button key={n} aria-label={cap(n)} title={cap(n)} style={{ background: c }} onClick={() => run("home_lights", { color: n })} />)}</div>
        <div className="chips">{data.scenes.map((s) => <button key={s} className="chip" onClick={() => run("home_scene", { name: s })}>{cap(s)}</button>)}</div>
      </Section>

      <Section title="Muzică">
        <div className="line"><span className="grow"><span className="t">{data.music.title || "Nimic acum"}</span></span>
          {data.music.state !== null && <><button className="btn small" onClick={() => run("home_music", { action: data.music.state === "playing" ? "pause" : "resume" })}>{data.music.state === "playing" ? "Pauză" : "Pornește"}</button>
            <button className="icon-btn" aria-label="Următoarea" onClick={() => run("home_music", { action: "next" })}><Icon name="chevron" size={18} /></button></>}</div>
        <form className="pick" onSubmit={(e) => { e.preventDefault(); if (query.trim()) { run("home_music_play", { query: query.trim() }); setQuery(""); } }}>
          <input className="input" placeholder="playlist, artist sau piesă" aria-label="Ce să pună" value={query} onChange={(e) => setQuery(e.target.value)} /><button className="btn" disabled={!query.trim()}>Pune</button>
        </form>
      </Section>

      <Section title="Aer condiționat" right={ac.current ? `${ac.current}° în cameră` : undefined}>
        <Seg<AcMode> label="Aer condiționat" value={(ac.state || "off") as AcMode} options={[["off", "Oprit"], ["heat", "Cald"], ["cool", "Rece"], ["auto", "Auto"]]}
          onChange={(m) => run("home_ac", { mode: m, temperature: m === "off" ? undefined : target })} />
        {ac.state && ac.state !== "off" && <div className="line"><span className="grow">Temperatura</span>
          <button className="icon-btn" aria-label="Mai rece" onClick={() => run("home_ac", { mode: ac.state, temperature: target - 1 })}>−</button><b className="v">{target}°</b>
          <button className="icon-btn" aria-label="Mai cald" onClick={() => run("home_ac", { mode: ac.state, temperature: target + 1 })}>+</button></div>}
      </Section>

      {data.presence !== null && <p className="note">{data.presence ? "Ești la birou." : "Nu e nimeni la birou."}</p>}
    </>
  );
}
