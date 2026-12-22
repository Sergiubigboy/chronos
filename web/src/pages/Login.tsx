import { api, ApiError } from "../lib/api";
import { PinPad } from "../components/PinPad";

export function Login({ name, length, onOk }: { name: string; length: number; onOk: () => void }) {
  return (
    <main className="lock full">
      <h1>{name}</h1>
      <PinPad length={length} onSubmit={async (pin) => {
        try { await api.post("/api/auth/login", { pin }); onOk(); return null; } catch (e) { return (e as ApiError).message; }
      }} />
      <p className="hint">Aparatul ăsta rămâne conectat 90 de zile.</p>
    </main>
  );
}
