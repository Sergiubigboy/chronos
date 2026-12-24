// "sun" follows daylight at home (the times come with /api/today), "system" follows the phone.
export type Theme = "dark" | "light" | "sun" | "system";
const KEY = "kairo-theme", SUN = "kairo-sun";
export const getTheme = () => (localStorage.getItem(KEY) as Theme) || "dark";

function isDark(t: Theme) {
  if (t === "system") return matchMedia("(prefers-color-scheme: dark)").matches;
  if (t !== "sun") return t === "dark";
  const [up, down] = (localStorage.getItem(SUN) || "07:00 19:00").split(" ");
  const now = new Date().toTimeString().slice(0, 5);
  return now < up || now >= down;
}
export function applyTheme() {
  const dark = isDark(getTheme());
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#07191c" : "#eef5f4");
}
export function setTheme(t: Theme) { localStorage.setItem(KEY, t); applyTheme(); }
export function setSun(up: string, down: string) { localStorage.setItem(SUN, `${up} ${down}`); if (getTheme() === "sun") applyTheme(); }
export function watchTheme() {
  applyTheme();
  setInterval(applyTheme, 60000);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
}
