// Phase 8, the fix round of the re-review: the code review's C-3 - item 16 (e) keeps a sign-in the tab gave up until
// its give-up is heard, but one path gave up nothing: after a reload the page reads the browser's unfinished sign-in
// (resume), and when that read fails its card offers "Sign in with your password". The run had no proof there (only
// a sign-in begun on screen sets it), so the give-up went with an empty proof - refused (403 not_this_sign_in), no
// cookie cleared - and nothing was kept as left: the next reload took the sign-in up again at "Enter your code -
// Signing in as ...", for its 5 minutes. Now the card's sign-in is the run's: its proof is the cookie read before
// asking, and the give-up goes with it - heard, the sign-in is gone; not heard, it is kept as left.
import { createHash } from "node:crypto";
import process from "node:process";
import { NETWORK, buttonsIn, loadPortal, portalServer, region, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const STATE = "GET /api/portal/auth/login/state";
const CANCEL = "POST /api/portal/auth/login/cancel";
const STEP = { next: "code", email: "ann@example.test", expires_at: "2026-11-28T09:05:00+00:00" };
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const KEY = "portal_left_sign_ins";
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const sha = (value) => createHash("sha256").update(value, "utf8").digest("hex");
const kept = () => JSON.parse(sessionStorage.getItem(KEY) || "null");
const cancelled = () => {
  document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  return { body: { status: "cancelled" } };
};
// a tab whose browser holds an unfinished sign-in (proof-1): I'm an employee - its read refused, the card
async function cardAfterReload(cancel) {
  server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: [BUSY, { body: STEP }], [CANCEL]: cancel });
  page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-1" } });
  page.App.boot();                                                      // an unfinished sign-in: taken up (resume)
  await wait(200);
  expect(h1()).toBe("Your sign-in could not be checked");
  const b = buttonsIn($("view")).find((x) => x.textContent.trim() === "Sign in with your password");
  b.focus();
  b.click();
  await wait(200);
}
// a reload of this tab: its sessionStorage and the browser's pending cookie stay
async function reload(more = {}) {
  const pending = document.cookie.split("; ").find((c) => c.startsWith("portal_pending_csrf="));
  vi.clearAllTimers();
  server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: { body: STEP }, ...more });
  page = loadPortal({ sameTab: true, cookies: pending ? { portal_pending_csrf: pending.split("=")[1] } : {} });
  page.App.boot();
  await wait(400);
}

describe("\"Sign in with your password\" on resume's card gives up the browser's sign-in (C-3)", () => {
  test("the give-up carries that sign-in's proof - heard: gone, nothing kept, the sign-in form", async () => {
    await cardAfterReload(cancelled);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");       // was: "" - refused
    expect(h1()).toBe("Sign in");
    expect(kept()).toBeNull();
  });

  test("not heard: kept as left - a reload does not take it up, and gives it up again", async () => {
    await cardAfterReload(NETWORK);
    expect(kept()).toEqual([sha("proof-1")]);
    expect(h1()).toBe("Sign in");
    await reload({ [CANCEL]: cancelled });
    expect(server.sent(STATE)).toEqual([]);                               // not resumed
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(h1()).toBe("How would you like to continue?");
    expect(kept()).toBeNull();
  });

  test("its proof is the one read before asking: another tab's newer sign-in meanwhile is not the one given up",
    async () => {
      server = portalServer({ [EMP_SESSION]: signedOut(), [CANCEL]: { status: 403, body: { detail: "Not this one.",
                                                                                          code: "not_this_sign_in" } },
                              [STATE]: () => { document.cookie = "portal_pending_csrf=proof-2; path=/"; return BUSY; } });
      page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-1" } });
      page.App.boot();
      await wait(200);
      const b = buttonsIn($("view")).find((x) => x.textContent.trim() === "Sign in with your password");
      b.click();
      await wait(200);
      expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
      expect(kept()).toEqual([sha("proof-1")]);                           // refused: the newer one's is not kept
      expect(region("oops")).toBe("");
    });
});
