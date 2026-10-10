// "Still there?" in the portal (Phase 6a-2 step 7, WCAG 2.2.1), driven in jsdom
// through the real app.js: the page asks GET .../auth/session (never activity)
// and opens a modal alert dialog two minutes before the idle end.
import {
  MIN, NETWORK, button, dialog, employeePages, loadPortal, portalServer, pressEscape, region,
  session, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const KEEP = "POST /api/portal/auth/session/keepalive";
let server;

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

// An employee signed in at T0 whose idle end is `idleMin` minutes away.
async function signedIn({ idleMin = 30, untilMin = 8 * 60, routes = {} } = {}) {
  server = portalServer({ ...employeePages(), [SESSION]: session({ idleMin, untilMin }),
                          ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(0);
  return page;
}

test("a page load asks the server who is signed in and shows them", async () => {
  await signedIn();
  expect(document.getElementById("who").textContent).toBe("ann@example.test");
  expect(server.sent(SESSION)[0].credentials).toBe("same-origin");
  expect(document.querySelector("h2").textContent).toBe("My training dashboard");
});

test("the header says the 8-hour end is the latest one (review C5: idle ends it sooner)", async () => {
  await signedIn();
  expect(document.getElementById("until").textContent).toBe("Sign-in ends by 17:00 at the latest");
});

test("asking how long the session lasts is a GET and never a keepalive", async () => {
  await signedIn();
  await wait(20 * MIN);
  expect(server.sent(SESSION).length).toBeGreaterThanOrEqual(2);
  expect(server.sent(KEEP)).toHaveLength(0);
  expect(dialog()?.open ?? false).toBe(false);
});

describe("two minutes before the idle end", () => {
  test("a modal alert dialog opens with the focus on Stay signed in", async () => {
    await signedIn({ idleMin: 3 });
    await wait(MIN + 1000);
    const d = dialog();
    expect(d.open).toBe(true);
    expect(d.getAttribute("role")).toBe("alertdialog");
    expect(d.classList.contains("card")).toBe(true);      // its colours: styles.test.js
    expect(document.getElementById("still-h").textContent).toBe("Still there?");
    expect(document.activeElement).toBe(button("Stay signed in", d));
  });

  test("goes by the server's clock, not the browser's", async () => {
    server = portalServer({ ...employeePages(), [SESSION]: session({ idleMin: 3, skewMin: 10 }) });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(MIN + 1000);
    expect(dialog()?.open).toBe(true);
  });

  test("Escape = stay: the keepalive is sent and the dialog closes", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: session({ idleMin: 32 }) } });
    await wait(MIN + 1000);
    server.on(SESSION, session({ idleMin: 30 }));
    pressEscape();
    await wait(200);
    expect(server.sent(KEEP)).toHaveLength(1);
    expect(server.sent(KEEP)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(dialog().open).toBe(false);
    expect(region("say")).toBe("You are still signed in.");
  });
});

// Review C1: the dialog changing under the user - another tab's activity
// closes it, or turns it into the 8-hour notice.
describe("the dialog changes under the user", () => {
  test("a poll that closes it says why", async () => {
    await signedIn({ idleMin: 3 });
    await wait(MIN + 1000);
    expect(dialog().open).toBe(true);
    server.on(SESSION, session({ idleMin: 30 }));          // used in another tab
    await wait(30_000);
    expect(dialog().open).toBe(false);
    expect(region("say")).toBe("You are still signed in - the portal was used in another tab.");
  });

  test("turned into the 8-hour notice, the focus goes to its first choice", async () => {
    await signedIn({ idleMin: 3, untilMin: 3.5 });          // the idle end first
    await wait(MIN + 1000);
    expect(document.activeElement).toBe(button("Stay signed in", dialog()));
    server.on(SESSION, session({ idleMin: 30, untilMin: 3.5 - 61 / 60 }));   // used elsewhere
    await wait(30_000);
    expect(document.getElementById("still-h").textContent).toMatch(/^Your sign-in ends at/);
    expect(document.activeElement).toBe(button("Keep working", dialog()));
  });

  test("a poll that changes nothing leaves the focus where the user put it", async () => {
    await signedIn({ idleMin: 3 });
    await wait(MIN + 1000);
    button("Sign out", dialog()).focus();
    await wait(30_000);
    expect(dialog().open).toBe(true);
    expect(document.activeElement).toBe(button("Sign out", dialog()));
  });
});

// Review B1: the page behind a modal dialog is inert - its live regions are
// not read. A choice in the dialog that fails says so INSIDE it.
describe("a choice in the dialog that fails", () => {
  const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." },
                 headers: { "Retry-After": "5" } };
  const err = () => document.getElementById("still-err");

  test("Stay signed in, the server busy: said in the dialog, which stays open", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: BUSY } });
    await wait(MIN + 1000);
    button("Stay signed in", dialog()).click();
    await wait(200);
    expect(region("oops")).toBe("");                 // the page behind the modal: never read
    expect(dialog().open).toBe(true);
    expect(dialog().contains(err())).toBe(true);
    expect(err().getAttribute("role")).toBe("alert");
    expect(err().classList.contains("field-error")).toBe(false);   // .field-error:empty is display:none
    expect(err().textContent).toBe('The server is busy - try again in a moment. Choose "Stay signed in" again.');
  });

  test("the same problem twice is said twice (emptied, then said again)", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: BUSY } });
    await wait(MIN + 1000);
    button("Stay signed in", dialog()).click();
    await wait(200);
    button("Stay signed in", dialog()).click();
    await wait(50);
    expect(err().textContent).toBe("");
    await wait(100);
    expect(err().textContent).toMatch(/^The server is busy/);
  });

  test("Stay signed in, no answer: said in the dialog in words, not the browser's", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: NETWORK } });
    await wait(MIN + 1000);
    button("Stay signed in", dialog()).click();
    await wait(200);
    expect(region("oops")).toBe("");
    expect(err().textContent).toBe('The portal did not answer. Choose "Stay signed in" again.');
  });

  test("Sign out that fails: said in the dialog", async () => {
    await signedIn({ idleMin: 3, routes: { "POST /api/portal/auth/logout": { status: 500, body: {} } } });
    await wait(MIN + 1000);
    button("Sign out", dialog()).click();
    await wait(200);
    expect(region("oops")).toBe("");
    expect(dialog().open).toBe(true);
    expect(err().textContent).toBe("Could not sign out - try again.");
  });

  test("an Escape the browser did not hold: the dialog comes back to say it", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: BUSY } });
    await wait(MIN + 1000);
    pressEscape({ held: false });
    await wait(200);
    expect(dialog().open).toBe(true);
    expect(err().textContent).toMatch(/^The server is busy/);
  });

  test("the next time the dialog opens, the old problem is gone", async () => {
    await signedIn({ idleMin: 3, routes: { [KEEP]: [BUSY, session({ idleMin: 6 })] } });
    await wait(MIN + 1000);
    button("Stay signed in", dialog()).click();
    await wait(200);
    server.on(SESSION, session({ idleMin: 6 }));
    button("Stay signed in", dialog()).click();
    await wait(200);
    expect(dialog().open).toBe(false);
    await wait(4 * MIN);
    expect(dialog().open).toBe(true);
    expect(err().textContent).toBe("");
  });
});

// Review A2 / CR-M2: when the 8-hour end comes first, nothing can extend it -
// the dialog only tells, its first (focused) choice keeps the user working
// (never "Sign out"), and once told it does not come back.
describe("two minutes before the 8-hour end", () => {
  const ending = () => signedIn({ idleMin: 30, untilMin: 3 });
  const visible = (d) => [...d.querySelectorAll("button")].filter((b) => !b.classList.contains("hidden"))
    .map((b) => b.textContent.trim());

  test("it says when the sign-in ends; Keep working is first and focused", async () => {
    await ending();
    await wait(MIN + 1000);
    const d = dialog();
    expect(d.open).toBe(true);
    expect(document.getElementById("still-h").textContent).toMatch(/^Your sign-in ends at 09:03/);
    expect(visible(d)).toEqual(["Keep working", "Sign out"]);
    expect(document.activeElement).toBe(button("Keep working", d));
  });

  test("Keep working closes it - no keepalive, and the next polls do not reopen it", async () => {
    await ending();
    await wait(MIN + 1000);
    button("Keep working", dialog()).click();
    await wait(0);
    expect(dialog().open).toBe(false);
    expect(document.activeElement.textContent).toBe("My training dashboard");   // back where the user was
    await wait(MIN);
    expect(server.sent(SESSION).length).toBeGreaterThanOrEqual(3);
    expect(dialog().open).toBe(false);
    expect(server.sent(KEEP)).toHaveLength(0);
  });

  test("Escape does the same as Keep working", async () => {
    await ending();
    await wait(MIN + 1000);
    pressEscape();
    await wait(MIN);
    expect(dialog().open).toBe(false);
    expect(server.sent(KEEP)).toHaveLength(0);
  });

  test("the idle end first still asks Still there?", async () => {
    await signedIn({ idleMin: 3, untilMin: 4 });
    await wait(MIN + 1000);
    expect(document.getElementById("still-h").textContent).toBe("Still there?");
    expect(visible(dialog())).toEqual(["Stay signed in", "Sign out"]);
  });
});
