import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const target = "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": target, "/public": target } },
  test: { environment: "jsdom" },
} as Parameters<typeof defineConfig>[0]);
