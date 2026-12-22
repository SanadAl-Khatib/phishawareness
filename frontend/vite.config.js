import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// This server is the one people use: run_web.bat and Start-Demo.bat start it. The console and its API are one origin
// here, so no other needs to read either: Vite's default lets every page of http://localhost, whatever its port - a
// GoPhish landing page at port 80 -, read both, with the signed-in person's cookie. And no page may put the console
// in a frame, where one click on that page presses a button of the console (docs/Administration.md asks it of every
// host). The dev server and `vite preview` alike (the final security review, screens-1 and screens-2).
const ALONE = {
  cors: false,
  headers: { "X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'" },
};

// In dev, proxy API calls to the FastAPI backend so the app can use
// same-origin relative URLs. For a separate production deployment, set
// VITE_API_BASE to the backend origin instead.
export default defineConfig({
  plugins: [react()],
  server: {
    ...ALONE,
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
  preview: ALONE,
  // Console component tests (`npm test`, also run in CI): jsdom + React
  // Testing Library; tests replace only fetch (src/test/server.js).
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.js"],
    unstubGlobals: true,
    restoreMocks: true,
  },
});
