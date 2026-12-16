import { FormEvent, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { toast } from "../lib/toast";
import { Icon } from "./Icon";
import { Sheet } from "./ui";

type Mode = null | "expense" | "journal" | "commitment" | "menu";
type Account = { id: number; name: string };
const PROJECTS = [
  ["personal", "Personal"], ["print3d", "Print 3D"], ["pokemon", "Pokémon"], ["haine", "Haine"], ["moviris", "Moviris"], ["cycling", "Cycling"],
] as const;

export function QuickAdd({ mode, onMode }: { mode: Mode; onMode: (m: Mode) => void }) {
  const close = () => onMode(null);
  return (
    <>
      <Sheet open={mode === "menu"} onClose={close} title="Adaugă">
        <div className="rows">
          {([["expense", "money", "Bani", "cheltuială sau încasare"], ["journal", "journal", "Jurnal", "o intrare pentru azi"],
             ["commitment", "commit", "Angajament", "ceva de făcut, cu oră"]] as const).map(([m, ic, t, d]) => (
            <button key={m} className="row button" onClick={() => onMode(m)}>
              <Icon name={ic} /><div className="grow"><div className="t">{t}</div><div className="sub">{d}</div></div>
            </button>
          ))}
        </div>
        <FreeText onDone={close} />
      </Sheet>
      <Sheet open={mode === "expense"} onClose={close} title="Bani"><Expense onDone={close} /></Sheet>
      <Sheet open={mode === "journal"} onClose={close} title="Jurnal"><JournalQuick onDone={close} /></Sheet>
      <Sheet open={mode === "commitment"} onClose={close} title="Angajament"><CommitmentQuick onDone={close} /></Sheet>
    </>
  );
}

function FreeText({ onDone }: { onDone: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try {
      const r = await api.post<{ text: string; via: string }>("/api/chat", { text });
      toast(r.text, r.text.includes("anulează"));
      onDone();
    } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="mt2">
      <label className="field"><span>Sau scrie liber</span>
        <input className="input" placeholder="am dat 45 pe filament" value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <button className="btn primary" style={{ width: "100%" }} disabled={busy || !text.trim()}>Trimite</button>
    </form>
  );
}

function Expense({ onDone }: { onDone: () => void }) {
  const [dir, setDir] = useState<"out" | "in">("out");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [account, setAccount] = useState<string>("");
  const [project, setProject] = useState<string>("");
  const [err, setErr] = useState("");
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    api.tool<{ accounts: Account[] }>("finance_accounts").then((r) => { setAccounts(r.accounts); setAccount(r.accounts[0]?.name || ""); });
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = parseFloat(amount.replace(",", "."));
    if (!v) { setErr("Scrie o sumă."); return; }
    const r = await api.tool("finance_add_transaction", { amount: v, direction: dir, note, account, project: project || undefined });
    if (!r.ok) { setErr(r.message); return; }
    toast(r.message.replace(" Scrie „anulează” dacă am greșit.", ""), true);
    onDone();
  }
  return (
    <form onSubmit={submit}>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button type="button" aria-pressed={dir === "out"} onClick={() => setDir("out")}>Cheltuială</button>
        <button type="button" aria-pressed={dir === "in"} onClick={() => setDir("in")}>Încasare</button>
      </div>
      <input ref={ref} className="input amount-input" inputMode="decimal" placeholder="0" aria-label="Suma în lei"
        value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^\d.,]/g, ""))} />
      <label className="field mt"><span>{dir === "out" ? "Pe ce" : "De la"}</span>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={dir === "out" ? "filament, kebab, benzină…" : "client, vânzare…"} />
      </label>
      {accounts.length > 1 && (
        <div className="field"><span>Cont</span>
          <div className="chips">{accounts.map((a) => <button type="button" key={a.id} className="chip" aria-pressed={account === a.name} onClick={() => setAccount(a.name)}>{a.name}</button>)}</div>
        </div>
      )}
      <div className="field"><span>Proiect</span>
        <div className="chips">
          <button type="button" className="chip" aria-pressed={project === ""} onClick={() => setProject("")}>auto</button>
          {PROJECTS.map(([k, l]) => <button type="button" key={k} className="chip" aria-pressed={project === k} onClick={() => setProject(k)}>{l}</button>)}
        </div>
      </div>
      {err && <div className="err">{err}</div>}
      <button className="btn primary" style={{ width: "100%" }}>Salvează</button>
    </form>
  );
}

function JournalQuick({ onDone }: { onDone: () => void }) {
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    try {
      const r = await api.tool("journal_add", { text });
      toast(r.message); onDone();
    } catch (e: any) {
      setErr(e.status === 423 ? "Jurnalul e blocat. Deschide-l din pagina Jurnal (PIN), sau scrie-mi în chat: „jurnal: …”." : e.message);
    }
  }
  return (
    <form onSubmit={submit}>
      <textarea className="textarea" autoFocus placeholder="Cum a fost?" value={text} onChange={(e) => setText(e.target.value)} />
      {err && <div className="err">{err}</div>}
      <button className="btn primary mt" style={{ width: "100%" }} disabled={!text.trim()}>Scrie în jurnal</button>
    </form>
  );
}

function CommitmentQuick({ onDone }: { onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [when, setWhen] = useState("+30m");
  const [time, setTime] = useState("");
  const [importance, setImportance] = useState(2);
  const [rec, setRec] = useState("");
  const [proof, setProof] = useState("none");
  const [err, setErr] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    const w = when === "time" ? time : when === "tomorrow" ? `mâine ${time || "09:00"}` : when;
    const r = await api.tool("commitments_add", { title, when: w, importance, recurrence: rec || undefined, proof });
    if (!r.ok) { setErr(r.message); return; }
    toast(r.message); onDone();
  }
  return (
    <form onSubmit={submit}>
      <label className="field"><span>Ce</span>
        <input className="input" autoFocus value={title} onChange={(e) => setTitle(e.target.value)} placeholder="sală, sun la contabil, mănâncă…" />
      </label>
      <div className="field"><span>Când</span>
        <div className="chips">
          {[["+30m", "în 30 min"], ["+1h", "într-o oră"], ["time", "azi la…"], ["tomorrow", "mâine la…"]].map(([k, l]) =>
            <button type="button" key={k} className="chip" aria-pressed={when === k} onClick={() => setWhen(k)}>{l}</button>)}
        </div>
        {(when === "time" || when === "tomorrow") && <input className="input mt" type="time" value={time} onChange={(e) => setTime(e.target.value)} required />}
      </div>
      <div className="field"><span>Importanță</span>
        <div className="seg">{[[1, "mic"], [2, "normal"], [3, "important"]].map(([k, l]) =>
          <button type="button" key={k} aria-pressed={importance === k} onClick={() => setImportance(k as number)}>{l}</button>)}</div>
      </div>
      <div className="field"><span>Se repetă</span>
        <div className="chips">{[["", "nu"], ["daily", "zilnic"], ["weekdays", "în cursul săptămânii"], ["weekly", "săptămânal"]].map(([k, l]) =>
          <button type="button" key={k} className="chip" aria-pressed={rec === k} onClick={() => setRec(k)}>{l}</button>)}</div>
      </div>
      <div className="field"><span>Dovadă</span>
        <div className="chips">{[["none", "fără"], ["reply", "răspuns"], ["photo", "poză"], ["nfc", "tag NFC"]].map(([k, l]) =>
          <button type="button" key={k} className="chip" aria-pressed={proof === k} onClick={() => setProof(k)}>{l}</button>)}</div>
      </div>
      {err && <div className="err">{err}</div>}
      <button className="btn primary" style={{ width: "100%" }} disabled={!title.trim()}>Notează</button>
    </form>
  );
}
