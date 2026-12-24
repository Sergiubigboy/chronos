import { useState } from "react";
import { api } from "../lib/api";
import { useData } from "../lib/live";
import { toast } from "../lib/toast";

type Found = { host: string; serial: string; name: string };
type P = Partial<Found> & { configured: boolean; online: boolean; job?: string; line: string };

/** Links the 3D printer: Kairo hears it on the network, he only types the access code from its screen. */
export function PrinterSetup() {
  const { data, reload } = useData<P>("/api/printer", ["printer"]);
  const [found, setFound] = useState<Found[] | null>(null);
  const [pick, setPick] = useState<Found>({ host: "", serial: "", name: "" });
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<"find" | "link" | null>(null);

  async function run(what: "find" | "link", fn: () => Promise<void>) {
    setBusy(what);
    try { await fn(); } catch (e) { toast((e as Error).message, { bad: true }); }
    setBusy(null);
  }
  const find = () => run("find", async () => {
    const r = await api.post<{ found: Found[] }>("/api/printer/find");
    setFound(r.found); setPick(r.found[0] || { host: "", serial: "", name: "" });
  });
  const link = () => run("link", async () => {
    const r = await api.post<{ message: string }>("/api/printer", { ...pick, code });
    toast(r.message); setCode(""); setFound(null); reload();
  });
  const forget = () => run("link", async () => { toast((await api.post<{ message: string }>("/api/printer/forget")).message); reload(); });

  if (!data) return null;
  if (data.configured) return (
    <div className="set-row">
      <div className="grow"><span className="t">{data.name || "Imprimanta"}</span><span className="sub">{[data.job, data.line].filter(Boolean).join(", ")}</span></div>
      <button className="btn small" disabled={!!busy} onClick={forget}>Dezleagă</button>
    </div>
  );
  if (!found) return (
    <div className="set-row">
      <div className="grow"><span className="t">Nu e legată încă</span><span className="sub">Pornește imprimanta și caut-o. Durează câteva secunde.</span></div>
      <button className="btn small" disabled={!!busy} onClick={find}>{busy ? "Caut…" : "Caută"}</button>
    </div>
  );
  const auto = found.some((f) => f.serial === pick.serial);
  return (
    <form className="printer-setup" onSubmit={(e) => { e.preventDefault(); link(); }}>
      {found.length > 1 && <label className="field"><span>Imprimanta</span>
        <select className="input" value={pick.serial} onChange={(e) => setPick(found.find((f) => f.serial === e.target.value)!)}>
          {found.map((f) => <option key={f.serial} value={f.serial}>{f.name || f.serial}</option>)}</select></label>}
      <p className="hint">{auto ? `Am găsit ${pick.name || "imprimanta"} la ${pick.host}.` : "N-am auzit nicio imprimantă. Scrie adresa și seria de pe ecranul ei."}</p>
      {!auto && <>
        <label className="field"><span>Adresa IP</span><input className="input" inputMode="decimal" autoComplete="off" value={pick.host} onChange={(e) => setPick({ ...pick, host: e.target.value })} /></label>
        <label className="field"><span>Seria</span><input className="input" autoComplete="off" autoCapitalize="characters" value={pick.serial} onChange={(e) => setPick({ ...pick, serial: e.target.value })} /></label>
      </>}
      <label className="field"><span>Codul de acces, de pe ecranul imprimantei, la rețea</span>
        <input className="input" autoComplete="off" autoCapitalize="none" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} /></label>
      <div className="actions"><button className="btn primary" disabled={!!busy || !code || !pick.host || !pick.serial}>{busy === "link" ? "Mă conectez…" : "Leagă"}</button>
        <button type="button" className="btn quiet" disabled={!!busy} onClick={find}>{busy === "find" ? "Caut…" : "Caută iar"}</button></div>
    </form>
  );
}
