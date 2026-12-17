import { useEffect, useState } from "react";

export type Page = "azi" | "bani" | "jurnal" | "chat" | "angajamente" | "rutine" | "casa" | "corp" | "setari" | "mai";
export const PAGES: { id: Page; label: string; icon: string }[] = [
  { id: "azi", label: "Azi", icon: "today" },
  { id: "bani", label: "Bani", icon: "money" },
  { id: "jurnal", label: "Jurnal", icon: "journal" },
  { id: "angajamente", label: "Angajamente", icon: "commit" },
  { id: "rutine", label: "Rutine", icon: "routine" },
  { id: "casa", label: "Casă", icon: "home" },
  { id: "corp", label: "Corp", icon: "body" },
  { id: "chat", label: "Chat", icon: "chat" },
  { id: "setari", label: "Setări", icon: "settings" },
];

const HASH = !!import.meta.env.VITE_DEMO; // demo build: #bani instead of /bani

function fromPath(): Page {
  const p = (HASH ? location.hash.slice(1) : location.pathname.replace(/^\//, "").split("/")[0]) as Page;
  return (PAGES.some((x) => x.id === p) || p === "mai") ? p : "azi";
}

export function go(p: Page) {
  if (fromPath() !== p) {
    if (HASH) location.hash = p === "azi" ? "" : p;
    else history.pushState({}, "", p === "azi" ? "/" : `/${p}`);
  }
  window.dispatchEvent(new Event("kairo:nav"));
  window.scrollTo({ top: 0 });
}

export function usePage(): Page {
  const [p, setP] = useState<Page>(fromPath());
  useEffect(() => {
    const f = () => setP(fromPath());
    window.addEventListener("popstate", f);
    window.addEventListener("hashchange", f);
    window.addEventListener("kairo:nav", f);
    return () => { window.removeEventListener("popstate", f); window.removeEventListener("hashchange", f); window.removeEventListener("kairo:nav", f); };
  }, []);
  return p;
}
