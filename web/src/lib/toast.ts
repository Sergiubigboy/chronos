import { useEffect, useState } from "react";
import type { Undo } from "./api";

export type Toast = { text: string; undo?: Undo; bad?: boolean; from?: string; id: number };
let push: ((t: Toast) => void) | null = null;
let n = 0;
export function toast(text: string, opts: { undo?: Undo; bad?: boolean; from?: string } = {}) { push?.({ text, ...opts, id: ++n }); }

export function useToast() {
  const [t, setT] = useState<Toast | null>(null);
  useEffect(() => { push = setT; return () => { push = null; }; }, []);
  useEffect(() => {
    if (!t) return;
    const h = setTimeout(() => setT(null), t.undo || t.from ? 7000 : t.bad ? 6000 : 3500);
    return () => clearTimeout(h);
  }, [t]);
  return [t, () => setT(null)] as const;
}
