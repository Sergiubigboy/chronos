import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { toast } from "../lib/toast";
import { go } from "../lib/nav";
import { Icon } from "../components/Icon";
import { Label, Toggle } from "../components/ui";

type S = { lights: { on: boolean; bri: number; rgb: number[] }; music: { state: string; title?: string; volume?: number };
  ac: { state: string; target?: number; current?: number }; presence: boolean | null;
  weather: { temp: number; desc: string; max: number; min: number; sunrise: string; sunset: string; simulated: boolean };
  scenes: string[]; simulated: { wled: boolean; ha: boolean } };
const SWATCH: [string, string][] = [["cald", "#ffaa5a"], ["alb", "#fff6ea"], ["roșu", "#ff3b1f"], ["portocaliu", "#ff7a1a"], ["verde", "#3bd47a"], ["albastru", "#2f6bff"], ["mov", "#9a4dff"]];

export function House() {
  const { data, reload } = useData<S>("/api/home", ["tool", "plan"]);
  const [bri, setBri] = useState(50);
  const [query, setQuery] = useState("");
  useEffect(() => { if (data) setBri(Math.round(data.lights.bri / 2.55)); }, [data?.lights.bri]);
  const t = async (name: string, args: Record<string, unknown>) => { const r = await api.tool(name, args); toast(r.message); reload(); };
  if (!data) return null;
  return (
    <>
      <div className="topbar"><button className="btn ghost small" onClick={() => go("tu")}><Icon name="back" size={18} />Tu</button><h1>Casă</h1>{(data.simulated.wled || data.simulated.ha) && <span className="pill">simulator</span>}</div>

      <section className="section">
        <div className="between">
          <div><div className="hero-num">{data.weather.temp}°</div><div className="muted">{data.weather.desc}, {data.weather.max}° / {data.weather.min}°</div></div>
          <div className="mono faint" style={{ fontSize: 12, textAlign: "right" }}>răsărit {data.weather.sunrise}<br />apus {data.weather.sunset}</div>
        </div>
      </section>

      <section className="section">
        <Label idx="01" right={<Toggle label="Lumina" on={!!data.lights.on} onChange={(v) => t("home_lights", { on: v })} />}>Lumină</Label>
        <input type="range" min={1} max={100} value={bri} aria-label="Luminozitate"
          onChange={(e) => setBri(+e.target.value)} onPointerUp={() => t("home_lights", { brightness: bri })} onKeyUp={() => t("home_lights", { brightness: bri })}
          style={{ width: "100%", accentColor: "var(--signal)" }} />
        <div className="between faint mono" style={{ fontSize: 11 }}><span>1%</span><span>{bri}%</span><span>100%</span></div>
        <div className="chips mt">{SWATCH.map(([n, c]) => (
          <button key={n} className="chip" onClick={() => t("home_lights", { color: n })} aria-label={n} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <i style={{ width: 12, height: 12, borderRadius: 12, background: c, display: "inline-block" }} />{n}</button>
        ))}</div>
        <div className="chips mt">{data.scenes.map((s) => <button key={s} className="chip" onClick={() => t("home_scene", { name: s })}>{s}</button>)}</div>
      </section>

      <section className="section">
        <Label idx="02">Muzică</Label>
        <div className="row"><Icon name="music" /><div className="grow"><div className="t">{data.music.title || "—"}</div><div className="sub">{data.music.state}</div></div>
          <div className="row-actions">
            <button className="btn small" onClick={() => t("home_music", { action: data.music.state === "playing" ? "pause" : "resume" })}>{data.music.state === "playing" ? "Pauză" : "Play"}</button>
            <button className="btn small" onClick={() => t("home_music", { action: "next" })}>›</button>
          </div></div>
        <form className="between mt" onSubmit={(e) => { e.preventDefault(); if (query) { t("home_music_play", { query }); setQuery(""); } }}>
          <input className="input" placeholder="Playlist, artist, piesă" value={query} onChange={(e) => setQuery(e.target.value)} />
          <button className="btn">Pune</button>
        </form>
      </section>

      <section className="section">
        <Label idx="03" right={data.ac.current ? `${data.ac.current}° în cameră` : undefined}>Aer condiționat</Label>
        <div className="seg">{[["off", "Oprit"], ["heat", "Cald"], ["cool", "Rece"], ["auto", "Auto"]].map(([m, l]) =>
          <button key={m} aria-pressed={data.ac.state === m} onClick={() => t("home_ac", { mode: m, temperature: m === "off" ? undefined : data.ac.target || 22 })}>{l}</button>)}</div>
      </section>

      <section className="section">
        <Label idx="04">Birou</Label>
        <div className="row"><div className="grow">Prezență (radar)</div><span className={`state ${data.presence ? "active" : ""}`}>{data.presence === null ? "—" : data.presence ? "ești aici" : "plecat"}</span></div>
      </section>
    </>
  );
}
