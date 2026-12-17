import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/300.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./styles.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";

if (import.meta.env.VITE_DEMO) await (await import("./demo/demo")).installDemo();

const saved = localStorage.getItem("kairo-theme");
if (saved) document.documentElement.dataset.theme = saved;

createRoot(document.getElementById("root")!).render(<App />);

if ("serviceWorker" in navigator && !import.meta.env.DEV && !import.meta.env.VITE_DEMO) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
