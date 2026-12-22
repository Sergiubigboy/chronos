import "@fontsource-variable/instrument-sans/index.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-ext-400.css";
import "./styles/app.css";
import "./styles/desk.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { watchTheme } from "./lib/theme";

if (import.meta.env.VITE_DEMO) await (await import("./demo/demo")).installDemo();
watchTheme();
createRoot(document.getElementById("root")!).render(<App />);

if ("serviceWorker" in navigator && !import.meta.env.DEV && !import.meta.env.VITE_DEMO) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
