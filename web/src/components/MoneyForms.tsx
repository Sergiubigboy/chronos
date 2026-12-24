import { FormEvent, ReactNode, useState } from "react";
import { act, MONEY_UNDO } from "../lib/api";
import { readAmount, todayIso } from "../lib/fmt";
import { Icon } from "./Icon";
import { Money, Seg, Sheet } from "./ui";

export type Account = { id: number; name: string; balance_minor: number; currency: string };
export type Tx = { id: number; date: string; direction: "in" | "out"; amount_minor: number; currency: string; kind: string; category: string | null; note: string;
  account: string; project: string | null; project_name: string | null; sale_id: number | null; item_id: number | null; transfer_ref: string | null };
export type Item = { id: number; name: string; qty_remaining: number; unit_cost_minor: number; estimated_value_minor: number | null; days_in_stock: number | null };
type Named = { slug: string; name: string };

const plain = (minor: number) => (minor / 100).toFixed(2).replace(/\.00$/, "").replace(".", ",");

export function Field({ label, children }: { label: string; children: ReactNode }) { return <label className="field"><span>{label}</span>{children}</label>; }
function Choice({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <fieldset className="field"><legend>{label}</legend>
      <div className="chips">{options.map(([v, l]) => <button type="button" key={v} className="chip" aria-pressed={value === v} onClick={() => onChange(v)}>{l}</button>)}</div>
    </fieldset>
  );
}
function Amount({ value, onChange, unit = "lei", label = "Suma" }: { value: string; onChange: (v: string) => void; unit?: string; label?: string }) {
  return (
    <label className="amount-field"><input autoFocus inputMode="decimal" placeholder="0" aria-label={label} value={value} size={Math.max(1, value.length)}
      onChange={(e) => onChange(e.target.value.replace(/[^\d.,]/g, ""))} /><span>{unit}</span></label>
  );
}
/** One submit path for every money form: no double taps, and the server's own words when something is wrong. */
function useSend(onDone: () => void) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (tool: string, args: Record<string, unknown>) => {
    if (busy) return;
    setBusy(true); setErr("");
    const r = await act(tool, args, MONEY_UNDO);
    setBusy(false);
    if (r.ok) onDone(); else setErr(r.message);
  };
  return { err, setErr, busy, send };
}
const unitOf = (a?: Account) => (a?.currency === "EUR" ? "€" : "lei");

export function AddMoney({ accounts, projects, fixed, onDone }: { accounts: Account[]; projects: Named[]; fixed?: string; onDone: () => void }) {
  const [dir, setDir] = useState<"out" | "in">("out");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [account, setAccount] = useState(accounts[0]?.name || "");
  const [project, setProject] = useState(fixed || "");
  const { err, setErr, busy, send } = useSend(onDone);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const v = readAmount(amount);
    if (!v) { setErr("Scrie o sumă."); return; }
    send("finance_add_transaction", { amount: v, direction: dir, note, account: account || undefined, currency: accounts.find((a) => a.name === account)?.currency, project: project || undefined });
  };
  return (
    <form onSubmit={submit}>
      <Seg label="Sensul" value={dir} onChange={setDir} options={[["out", "Am dat"], ["in", "Am primit"]]} />
      <Amount value={amount} onChange={setAmount} unit={unitOf(accounts.find((a) => a.name === account))} />
      <Field label={dir === "out" ? "Pe ce" : "De la cine sau pentru ce"}><input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={dir === "out" ? "filament, benzină, prânz" : "client, vânzare"} /></Field>
      {accounts.length > 1 && <Choice label="Cont" value={account} onChange={setAccount} options={accounts.map((a) => [a.name, a.name])} />}
      {!fixed && <Choice label="Proiect" value={project} onChange={setProject} options={[["", "ghicește Kairo"], ...projects.map((p) => [p.slug, p.name] as [string, string])]} />}
      {err && <p className="err" role="alert">{err}</p>}
      <button className="btn primary wide" disabled={busy}>Notează</button>
    </form>
  );
}

const KIND_RO: Record<string, string> = { sale: "O vânzare. Dacă o ștergi, marfa se întoarce pe stoc.", invest: "Marfă cumpărată. Dacă o ștergi, dispare și de pe stoc.",
  transfer: "Un transfer între conturile tale. Dacă îl ștergi, dispare din amândouă.", adjust: "O corectură de sold." };

export function TxSheet({ tx, accounts, projects, categories, onClose }: { tx: Tx; accounts: Account[]; projects: Named[]; categories: string[]; onClose: () => void }) {
  const [amount, setAmount] = useState(plain(tx.amount_minor));
  const [dir, setDir] = useState(tx.direction);
  const [note, setNote] = useState(tx.note || "");
  const [category, setCategory] = useState(tx.category || "");
  const [account, setAccount] = useState(tx.account);
  const [project, setProject] = useState(tx.project || "");
  const [date, setDate] = useState(tx.date);
  const { err, setErr, busy, send } = useSend(onClose);
  const free = tx.kind === "normal";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const v = readAmount(amount);
    if (!v) { setErr("Scrie o sumă."); return; }
    const ch: Record<string, unknown> = {};
    if (note !== (tx.note || "")) ch.note = note;
    if (date !== tx.date) ch.date = date;
    if (free) {
      if (Math.round(v * 100) !== tx.amount_minor) ch.amount = v;
      if (dir !== tx.direction) ch.direction = dir;
      if (category !== (tx.category || "")) ch.category = category;
      if (account !== tx.account) ch.account = account;
      if (project !== (tx.project || "")) ch.project = project;
    }
    if (!Object.keys(ch).length) { onClose(); return; }
    send("finance_update_transaction", { id: tx.id, ...ch });
  };
  return (
    <Sheet open onClose={onClose} title={free ? "Schimbă mișcarea" : tx.note || "Mișcare"}>
      <form onSubmit={submit}>
        {free ? <>
          <Seg label="Sensul" value={dir} onChange={setDir} options={[["out", "Am dat"], ["in", "Am primit"]]} />
          <Amount value={amount} onChange={setAmount} unit={tx.currency === "EUR" ? "€" : "lei"} />
        </> : <p className="sheet-sub"><Money minor={tx.amount_minor} cur={tx.currency} />, {tx.account}. {KIND_RO[tx.kind]}</p>}
        <Field label="Notiță"><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <div className="two">
          <Field label="Data"><input className="input" type="date" max={todayIso()} value={date} onChange={(e) => e.target.value && setDate(e.target.value)} /></Field>
          {free && <Field label="Categorie"><select className="input" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">fără</option>{categories.map((c) => <option key={c}>{c}</option>)}</select></Field>}
        </div>
        {free && <Choice label="Cont" value={account} onChange={setAccount} options={accounts.filter((a) => a.currency === tx.currency).map((a) => [a.name, a.name])} />}
        {free && <Choice label="Proiect" value={project} onChange={setProject} options={projects.map((p) => [p.slug, p.name])} />}
        {err && <p className="err" role="alert">{err}</p>}
        <button className="btn primary wide" disabled={busy}>Salvează</button>
        <button type="button" className="btn quiet wide danger-text" disabled={busy} onClick={() => send("finance_delete_transaction", { id: tx.id })}><Icon name="trash" size={18} />Șterge</button>
      </form>
    </Sheet>
  );
}

export function AccountSheet({ account, accounts, onClose }: { account: Account; accounts: Account[]; onClose: () => void }) {
  const others = accounts.filter((a) => a.id !== account.id);
  const [mode, setMode] = useState<"move" | "fix">("fix");
  const [amount, setAmount] = useState("");
  const [to, setTo] = useState(others[0]?.name || "");
  const { err, setErr, busy, send } = useSend(onClose);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const v = readAmount(amount);
    if (v === null || (mode === "move" && !v)) { setErr("Scrie o sumă."); return; }
    if (mode === "fix") send("finance_adjust_balance", { account: account.name, actual_balance: v });
    else send("finance_transfer", { amount: v, from_account: account.name, to_account: to });
  };
  return (
    <Sheet open onClose={onClose} title={account.name}>
      <form onSubmit={submit}>
        <p className="sheet-sub">Kairo știe de <Money minor={account.balance_minor} cur={account.currency} />.</p>
        {others.length > 0 && <Seg label="Ce faci" value={mode} onChange={(m) => { setMode(m); setAmount(""); setErr(""); }} options={[["fix", "Corectează suma"], ["move", "Mută în alt cont"]]} />}
        <Amount value={amount} onChange={setAmount} unit={unitOf(account)} label={mode === "fix" ? "Cât ai de fapt" : "Cât muți"} />
        <p className="hint">{mode === "fix" ? "Scrie cât e de fapt acolo. Diferența se notează ca o corectură, nu ca o cheltuială." : "Nu e cheltuială, banii doar își schimbă locul."}</p>
        {mode === "move" && <Choice label="Unde" value={to} onChange={setTo} options={others.map((a) => [a.name, a.name])} />}
        {err && <p className="err" role="alert">{err}</p>}
        <button className="btn primary wide" disabled={busy}>{mode === "fix" ? "Corectează" : "Mută"}</button>
      </form>
    </Sheet>
  );
}

export function SellSheet({ item, project, accounts, onClose }: { item: Item; project: string; accounts: Account[]; onClose: () => void }) {
  const [price, setPrice] = useState("");
  const [qty, setQty] = useState(1);
  const [fees, setFees] = useState("");
  const [platform, setPlatform] = useState("");
  const [account, setAccount] = useState(accounts[0]?.name || "");
  const [pending, setPending] = useState<"da" | "nu">("nu");
  const { err, setErr, busy, send } = useSend(onClose);
  const v = readAmount(price), f = readAmount(fees) || 0;
  const profit = v ? Math.round((v - f) * 100) - item.unit_cost_minor * qty : null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!v) { setErr("Cu cât ai vândut?"); return; }
    send("finance_sell", { name: item.name, item_id: item.id, price: v, quantity: qty, fees: f, platform, account, pending: pending === "da", project });
  };
  return (
    <Sheet open onClose={onClose} title={`Am vândut ${item.name}`}>
      <form onSubmit={submit}>
        <Amount value={price} onChange={setPrice} label="Cât ai luat în total" />
        {profit !== null && <p className="hint">Rămâi cu <b className={profit >= 0 ? "good" : "bad"}><Money minor={profit} sign /></b> după marfă și comision.</p>}
        {item.qty_remaining > 1 && (
          <Choice label={`Câte din ${item.qty_remaining}`} value={String(qty)} onChange={(x) => setQty(+x)} options={Array.from({ length: Math.min(8, item.qty_remaining) }, (_, k) => [String(k + 1), String(k + 1)])} />
        )}
        <div className="two">
          <Field label="Unde"><input className="input" value={platform} onChange={(e) => setPlatform(e.target.value)} placeholder="Vinted, OLX" /></Field>
          <Field label="Comision"><input className="input" inputMode="decimal" value={fees} onChange={(e) => setFees(e.target.value.replace(/[^\d.,]/g, ""))} placeholder="0" /></Field>
        </div>
        <fieldset className="field"><legend>Banii</legend><Seg label="Banii" value={pending} onChange={setPending} options={[["nu", "I-am primit"], ["da", "Sunt pe drum"]]} /></fieldset>
        {accounts.length > 1 && <Choice label="Cont" value={account} onChange={setAccount} options={accounts.filter((a) => a.currency === "RON").map((a) => [a.name, a.name])} />}
        {err && <p className="err" role="alert">{err}</p>}
        <button className="btn primary wide" disabled={busy}>Notează vânzarea</button>
      </form>
    </Sheet>
  );
}
