import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Demo build (VITE_DEMO=1) loads the fonts from Google Fonts instead of bundling the font files.
const demo = !!process.env.VITE_DEMO;
const empty = new URL("./src/demo/empty.css", import.meta.url).pathname;

export default defineConfig({
  plugins: [react()],
  resolve: demo ? { alias: [{ find: /^@fontsource(-variable)?\/.*\.css$/, replacement: empty }] } : {},
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8420", ws: true },
      "/confirm": "http://127.0.0.1:8420",
    },
  },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 600 },
});
