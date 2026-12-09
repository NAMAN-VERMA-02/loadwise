import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// /api goes to the local planner: python -m loadwise.server
export default defineConfig({
  plugins: [react()],
  base: "./",
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
