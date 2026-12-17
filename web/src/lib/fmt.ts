export function splitMoney(minor: number) {
  const neg = minor < 0;
  const v = Math.abs(minor);
  const whole = Math.floor(v / 100).toLocaleString("ro-RO").replace(/\s/g, ".");
  const cents = String(v % 100).padStart(2, "0");
  return { neg, whole, cents };
}

export function lei(minor: number, opts: { sign?: boolean; cur?: string } = {}) {
  const { neg, whole, cents } = splitMoney(minor);
  const s = neg ? "−" : opts.sign && minor > 0 ? "+" : "";
  const unit = opts.cur === "EUR" ? "€" : "lei";
  return `${s}${whole}${cents === "00" ? "" : "," + cents} ${unit}`;
}

const DAYS = ["duminică", "luni", "marți", "miercuri", "joi", "vineri", "sâmbătă"];
const MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"];
const MON3 = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "nov", "dec"];

export const dayName = (d: Date) => DAYS[d.getDay()];
export const longDate = (d: Date) => `${DAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]}`;
export const shortDate = (iso: string) => {
  const d = new Date(iso.length === 10 ? iso + "T12:00:00" : iso);
  return `${d.getDate()} ${MON3[d.getMonth()]}`;
};
export const hm = (iso?: string | null) => (iso ? iso.slice(11, 16) : "");
export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
export function relDay(iso: string) {
  const t = todayIso();
  if (iso === t) return "azi";
  const y = new Date(); y.setDate(y.getDate() - 1);
  const yi = `${y.getFullYear()}-${String(y.getMonth() + 1).padStart(2, "0")}-${String(y.getDate()).padStart(2, "0")}`;
  if (iso === yi) return "ieri";
  return shortDate(iso);
}
export const STATE_RO: Record<string, string> = {
  planned: "planificat", active: "acum", postponed: "amânat", done: "făcut", missed: "ratat", skipped: "sărit", cancelled: "anulat", excused: "scuzat",
};
