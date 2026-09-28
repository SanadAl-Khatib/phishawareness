import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, proxy API calls to the FastAPI backend so the app can use
// same-origin relative URLs. For a separate production deployment, set
// VITE_API_BASE to the backend origin instead.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
  // Console component tests (`npm test`, also run in CI): jsdom + React
  // Testing Library; tests replace only fetch (src/test/server.js).
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.js"],
    unstubGlobals: true,
    restoreMocks: true,
  },
});
