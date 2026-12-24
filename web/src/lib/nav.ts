import { useEffect, useState } from "react";

// Four places, each with one meaning: Azi (what's next), Bani (projects), Jurnal (what was), Tu (what Kairo learned).
// Sub-pages hang under them: azi/liste, azi/cauta, bani/<project>, tu/setari, tu/casa, tu/cifre.
export type Page = "azi" | "bani" | "jurnal" | "tu";
export type Route = { page: Page; sub: string | null };
export const PAGES: { id: Page; label: string; icon: string }[] = [
  { id: "azi", label: "Azi", icon: "today" },
  { id: "bani", label: "Bani", icon: "money" },
  { id: "jurnal", label: "Jurnal", icon: "journal" },
  { id: "tu", label: "Tu", icon: "you" },
];

const HASH = !!import.meta.env.VITE_DEMO; // demo build: #bani instead of /bani

function fromPath(): Route {
  const raw = HASH ? location.hash.slice(1) : location.pathname.replace(/^\//, "");
  const [p, sub] = raw.split("/") as [Page, string | undefined];
  return PAGES.some((x) => x.id === p) ? { page: p, sub: sub ? decodeURIComponent(sub) : null } : { page: "azi", sub: null };
}

export function go(p: Page, sub?: string | null) {
  const path = p === "azi" && !sub ? "" : sub ? `${p}/${encodeURIComponent(sub)}` : p;
  const cur = HASH ? location.hash.slice(1) : location.pathname.replace(/^\//, "");
  if (cur !== path) {
    if (HASH) location.hash = path;
    else history.pushState({}, "", "/" + path);
  }
  window.dispatchEvent(new Event("kairo:nav"));
  window.scrollTo({ top: 0 });
}

export function useRoute(): Route {
  const [r, setR] = useState<Route>(fromPath());
  useEffect(() => {
    const f = () => setR(fromPath());
    window.addEventListener("popstate", f);
    window.addEventListener("hashchange", f);
    window.addEventListener("kairo:nav", f);
    return () => { window.removeEventListener("popstate", f); window.removeEventListener("hashchange", f); window.removeEventListener("kairo:nav", f); };
  }, []);
  return r;
}
