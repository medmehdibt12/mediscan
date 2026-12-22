import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// En production, FastAPI sert le build sur /web/ et l'API est sur la même origine.
// En développement (npm run dev), Vite relaie les routes de l'API vers le backend local.
const API = process.env.VITE_API_TARGET ?? "http://localhost:8000";
const prefixes = ["/auth", "/scans", "/medications", "/interactions", "/schedule", "/notifications", "/chat", "/catalog", "/products", "/drugs", "/health", "/knowledge", "/health-profile", "/allergies", "/analysis", "/lab"];

export default defineConfig({
  base: "/web/",
  plugins: [react()],
  server: { port: 5173, proxy: Object.fromEntries(prefixes.map((p) => [p, { target: API, changeOrigin: true }])) },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 700 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
