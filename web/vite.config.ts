import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // Keep small fonts as files: our browser rules don't allow files written inside the CSS.
  build: { assetsInlineLimit: 0 },
  // While developing, the page runs on its own port and passes these calls on to the app.
  server: {
    proxy: Object.fromEntries(
      ["/api", "/mcp", "/healthz"].map((path) => [path, "http://127.0.0.1:8000"]),
    ),
  },
});
