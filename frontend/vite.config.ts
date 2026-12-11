// Vite builds the pages into dist/ (inside Docker: frontend/Dockerfile). `npm run dev` serves them
// with live reload and forwards /api to the API started with `python -m api` (needs Node; not on the
// company machine — see README, "The customer lookup").
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// ── Config ──────────────────────────────────────────────────────────────
const API_FOR_DEV_SERVER = "http://127.0.0.1:8000";
// ────────────────────────────────────────────────────────────────────────

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": API_FOR_DEV_SERVER } },
  build: {
    modulePreload: { polyfill: false },   // every supported browser has it; one script less
    sourcemap: false,                     // the pages' source stays out of the server
  },
});
