// The portal's page tests (`npm run test:portal`, also run in CI): the real
// portal/app/static/index.html and the scripts it loads, in jsdom, with only fetch and the
// clock replaced (portal/spa-tests/harness.js). They live with the portal and
// run on the console's Vitest + jsdom - nothing installed for them.
import { defineConfig } from "vitest/config";

export default defineConfig({
  server: { fs: { allow: [".", "../portal/spa-tests", "../portal/app/static"] } },
  test: {
    dir: "../portal/spa-tests",
    include: ["**/*.test.js"],
    environment: "jsdom",
    globals: true,                 // the portal has no node_modules to import vitest from
    unstubGlobals: true,
    restoreMocks: true,
  },
});
