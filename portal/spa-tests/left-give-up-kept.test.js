// Phase 8, the portal plan's item 16 (e) and (f) - the user's I1 list. (e) A left sign-in's give-up the server did not
// hear (no answer, a busy server): the sign-in stayed in the browser (its cookie pair) for its 5 minutes, and a reload
// of the tab took it up again at "Enter your code - Signing in as ..." for whoever sat there. (f) A link page that took
// the tab over a code step ALREADY on screen gave that sign-in up nowhere: a reload took it up again too. Now the tab
// keeps, in its sessionStorage, the SHA-256 of each left sign-in's proof - never the proof (N654's way) - until its
// give-up is heard; at load such a sign-in is no sign-in to take up: it is given up again, quietly. And a link page
// over a code step gives that step up, as "Use another account" does.
import { createHash } from "node:crypto";
import { NETWORK, deferred, employeePages, loadPortal, portalServer, signedOut, unloadPortal, wait, buttonsIn } from
  "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const CANCEL = "POST /api/portal/auth/login/cancel";
const INSPECT = "POST /api/portal/account/link/inspect";
const EMAIL = "ann@example.test";
const STEP = { next: "code", email: EMAIL, expires_at: "2026-11-28T09:05:00+00:00" };
const START = "How would you like to continue?";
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
  window.location.hash = "";
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const button = (label) => buttonsIn($("view")).find((b) => b.textContent.trim() === label);
const sha = (value) => createHash("sha256").update(value, "utf8").digest("hex");
const kept = () => JSON.parse(sessionStorage.getItem(KEY) || "null");
// the server's own cookies: a password step's yes sets the unfinished sign-in's pair, a heard cancel clears it
const begins = (proof = "proof-1") => () => {
  document.cookie = `portal_pending_csrf=${proof}; path=/`;
  return { body: STEP };
};
const cancelled = () => {
  document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  return { body: { status: "cancelled" } };
};
function routes(more = {}) {
  return { [EMP_SESSION]: signedOut(), ...employeePages(), [STATE]: { body: STEP },
           [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } }, ...more };
}
function signIn() {
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
}
// a password step on its way, the start page chosen, then its late yes - its give-up answered `cancel`
async function leftWithItsYes(cancel) {
  const held = deferred();
  server = portalServer(routes({ [LOGIN]: () => held.promise, [CANCEL]: cancel }));
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  signIn();
  await wait(200);
  button("Back to the start page").click();
  await wait(200);
  held.resolve(begins()());
  await wait(400);
  expect(server.sent(CANCEL)).toHaveLength(1);
}
// a reload of this tab: the tab's sessionStorage and the browser's cookies stay (here: the unfinished sign-in's)
async function reload(more) {
  const pending = document.cookie.split("; ").find((c) => c.startsWith("portal_pending_csrf="));
  vi.clearAllTimers();
  server = portalServer(routes(more));
  page = loadPortal({ sameTab: true, cookies: pending ? { portal_pending_csrf: pending.split("=")[1] } : {} });
  page.App.boot();
  await wait(400);
}

describe("(e) a left sign-in's give-up not heard", () => {
  test("kept as left in this tab - its SHA-256, never the proof", async () => {
    await leftWithItsYes(NETWORK);
    expect(kept()).toEqual([sha("proof-1")]);
    expect(sessionStorage.getItem(KEY)).not.toContain("proof-1");
  });

  test("a reload does not take it up: the start page, and the give-up again - heard, nothing kept", async () => {
    await leftWithItsYes(NETWORK);
    await reload({ [CANCEL]: cancelled });
    expect(h1()).toBe(START);
    expect(server.sent(STATE)).toEqual([]);                              // not resumed
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(kept()).toBeNull();
  });

  test("... and again not heard: still kept; the next I'm an employee shows the sign-in form, not the code step",
    async () => {
      await leftWithItsYes(NETWORK);
      await reload({ [CANCEL]: NETWORK });
      expect(kept()).toEqual([sha("proof-1")]);
      page.App.enter("employee");
      await wait(200);
      expect(h1()).toBe("Sign in");
      expect(server.sent(STATE)).toEqual([]);
    });

  test("heard at once: nothing kept", async () => {
    await leftWithItsYes(cancelled);
    expect(kept()).toBeNull();
  });

  test("another sign-in begun in this browser since (another proof): taken up as before; the old record goes",
    async () => {
      await leftWithItsYes(NETWORK);
      document.cookie = "portal_pending_csrf=proof-2; path=/";           // another tab's new sign-in
      await reload();
      expect(h1()).toBe("Enter your code");
      expect(server.sent(STATE)).toHaveLength(1);
      expect(kept()).toBeNull();
    });

  test("a record of another shape counts as none and is removed", async () => {
    sessionStorage.setItem(KEY, JSON.stringify({ proof: "proof-1" }));
    document.cookie = "portal_pending_csrf=proof-1; path=/";
    await reload();
    expect(h1()).toBe("Enter your code");                                // an unfinished sign-in, as before
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });
});

describe("(f) a link page over a code step on screen", () => {
  async function codeStepThenLink(cancel) {
    server = portalServer(routes({ [LOGIN]: begins(), [CANCEL]: cancel }));
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    signIn();
    await wait(200);
    expect(h1()).toBe("Enter your code");
    window.location.hash = "#link=tok-123";
    await wait(400);
    expect(h1()).toBe("Choose a new password");
  }

  test("gives that sign-in up at once, with its proof - quietly", async () => {
    await codeStepThenLink(cancelled);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(kept()).toBeNull();
    expect($("oops").textContent).toBe("");
  });

  test("not heard: kept as left - a reload does not take it up", async () => {
    await codeStepThenLink(NETWORK);
    expect(kept()).toEqual([sha("proof-1")]);
    await reload({ [CANCEL]: cancelled });
    expect(h1()).toBe(START);
    expect(server.sent(STATE)).toEqual([]);
  });
});

describe("(e) Use another account, its give-up not heard", () => {
  test("kept as left: a reload shows the start page, not the code step it gave up", async () => {
    server = portalServer(routes({ [LOGIN]: begins(), [CANCEL]: NETWORK }));
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    signIn();
    await wait(200);
    expect(h1()).toBe("Enter your code");
    button("Use another account").click();
    await wait(400);
    expect(h1()).toBe("Sign in");
    expect(kept()).toEqual([sha("proof-1")]);
    await reload({ [CANCEL]: cancelled });
    expect(h1()).toBe(START);
    expect(server.sent(STATE)).toEqual([]);
    expect(kept()).toBeNull();
  });
});
