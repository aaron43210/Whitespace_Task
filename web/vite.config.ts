import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server proxies /v1 to the api; in docker, Caddy does the same
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": "http://localhost:8000" } },
});
