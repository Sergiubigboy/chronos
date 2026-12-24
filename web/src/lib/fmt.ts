export function splitMoney(minor: number) {
  const v = Math.abs(Math.round(minor));
  const whole = String(Math.floor(v / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return { neg: minor < 0, whole, cents: String(v % 100).padStart(2, "0") };
}

const DAYS = ["duminică", "luni", "marți", "miercuri", "joi", "vineri", "sâmbătă"];
const MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"];
const MON3 = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "nov", "dec"];

export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const longDate = (d: Date) => `${DAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]}`;
const parse = (iso: string) => new Date(iso.length === 10 ? iso + "T12:00:00" : iso);
export const shortDate = (iso: string) => {
  const d = parse(iso);
  return `${d.getDate()} ${MON3[d.getMonth()]}${d.getFullYear() !== new Date().getFullYear() ? ` ${d.getFullYear()}` : ""}`;
};
export const dayLong = (iso: string) => longDate(parse(iso));
export const hm = (iso?: string | null) => (iso ? iso.slice(11, 16) : "");
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const todayIso = () => isoDay(new Date());
export function relDay(iso: string) {
  const y = new Date(); y.setDate(y.getDate() - 1);
  return iso === todayIso() ? "azi" : iso === isoDay(y) ? "ieri" : shortDate(iso);
}

/** Romanian counting: 1 zi, 5 zile, 23 de zile. */
export function count(n: number, one: string, many: string) {
  if (n === 1) return `1 ${one}`;
  const r = Math.abs(n) % 100;
  return `${n} ${r >= 20 || (r === 0 && n !== 0) ? "de " : ""}${many}`;
}
export const minutesOf = (t: string) => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
/** "peste 55 min", "peste 3 h 10", "de 20 min" */
export function awayFrom(t: string, now: Date) {
  const d = minutesOf(t) - (now.getHours() * 60 + now.getMinutes());
  const a = Math.abs(d);
  if (a < 1) return "acum";
  const h = Math.floor(a / 60), m = a % 60;
  const txt = !h ? `${a} min` : m ? `${h} h ${m} min` : `${h} h`;
  return d > 0 ? `peste ${txt}` : `de ${txt}`;
}
export const STATE_RO: Record<string, string> = {
  planned: "planificat", active: "acum", postponed: "amânat", done: "făcut", missed: "ratat", skipped: "sărit", cancelled: "anulat", excused: "scuzat",
};
/** "1.234,50" or "1234.5" typed by hand → a number, or null. */
export function readAmount(s: string): number | null {
  let t = s.replace(/\s/g, "");
  if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
  const v = Number(t);
  return t && Number.isFinite(v) ? v : null;
}
