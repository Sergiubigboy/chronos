import { useEffect, useState } from "react";
/** The current time, refreshed on every full minute (and when the page wakes up). */
export function useMinute() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    let h: number;
    const tick = () => { clearTimeout(h); const d = new Date(); setNow(d); h = window.setTimeout(tick, 60050 - (d.getTime() % 60000)); };
    tick();
    document.addEventListener("visibilitychange", tick);
    return () => { clearTimeout(h); document.removeEventListener("visibilitychange", tick); };
  }, []);
  return now;
}
