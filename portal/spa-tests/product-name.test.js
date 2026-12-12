// Phase 8, the tidy step (T4): the product's name was written in the page's code twice (the tab's title, the sign-in
// cards' head) and in index.html three times (its <title>, the phone bar, the rail). Now the code has one PRODUCT
// constant, and index.html's copies are held to it - none can drift.
import { SOURCE, loadPortal, portalServer, unloadPortal, wait } from "./harness.js";

let server;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});

test("the code names the product once, as a constant, and the card's head escapes it", () => {
  const code = SOURCE.replace(/\/\*[\s\S]*?\*\//g, "");                 // core.js' header comment names it too
  expect(code.match(/Awareness & Remediation Portal/g)).toHaveLength(1);
  expect(code).toMatch(/const PRODUCT='Awareness & Remediation Portal';/);
  expect(SOURCE).not.toMatch(/Awareness &amp; Remediation Portal/);
  expect(SOURCE).toMatch(/<span class="name">\$\{esc\(PRODUCT\)\}<\/span>/);
});

// (Gate 2's G1: a fourth - the cover's head, the sign-in cards' mark and name - D14)
test("index.html's copies say the code's name - its title, the phone bar, the rail, the cover", () => {
  const page = loadPortal();
  expect(page.App.PRODUCT).toBe("Awareness & Remediation Portal");
  expect(document.title).toBe(page.App.PRODUCT);
  for (const where of [".phone-bar .name", ".brand .name", "#away .card-brand .name"]) {
    expect(document.querySelector(where).textContent, where).toBe(page.App.PRODUCT);
  }
});

test("the start page's title is the name alone; a screen's title ends with it, and a sign-in card opens with it",
  async () => {
    server = portalServer({ "GET /api/portal/auth/session": { status: 401, body: { detail: "Sign in.", code: "signed_out" } } });
    const page = loadPortal();
    document.title = "";
    page.App.boot();
    await wait(200);
    expect(document.title).toBe(page.App.PRODUCT);
    page.App.enter("employee");
    await wait(200);
    expect(document.title).toBe(`Sign in - ${page.App.PRODUCT}`);
    expect(document.querySelector(".card-brand .name").textContent).toBe(page.App.PRODUCT);
  });
