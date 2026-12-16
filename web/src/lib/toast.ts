import { useEffect, useState } from "react";

type T = { text: string; undo?: boolean; id: number };
let push: ((t: T) => void) | null = null;
let n = 0;
export function toast(text: string, undo = false) { push?.({ text, undo, id: ++n }); }

export function useToast() {
  const [t, setT] = useState<T | null>(null);
  useEffect(() => {
    push = (x) => setT(x);
    return () => { push = null; };
  }, []);
  useEffect(() => {
    if (!t) return;
    const h = setTimeout(() => setT(null), t.undo ? 6000 : 3500);
    return () => clearTimeout(h);
  }, [t]);
  return [t, () => setT(null)] as const;
}
