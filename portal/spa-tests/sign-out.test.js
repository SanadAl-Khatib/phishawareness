// Signing out of the portal (review CR-M1): only the server's yes signs the
// browser out - its session and the httpOnly cookie stay otherwise, and the
// next person at a shared computer would be let in as this one. The session
// signed out is the one this tab watches (a link page leaves the account it
// took the tab from: its watch stops - FX100).
import {
  MIN, NETWORK, button, dialog, employeePages, loadPortal, portalServer, region, session,
  unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function employee(routes = {}) {
  server = portalServer({ ...employeePages(), [EMP_SESSION]: session(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(0);
}
async function admin({ idleMin = 30, routes = {} } = {}) {
  server = portalServer({
    [ADM_SESSION]: session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1",
                             idleMin }),
    "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(0);
}
const signOut = async () => { document.getElementById("logoutBtn").click(); await wait(200); };
const who = () => document.getElementById("who").textContent;

test("the server's yes signs the browser out", async () => {
  await employee({ [EMP_OUT]: { body: { status: "signed_out" } } });
  await signOut();
  expect(server.sent(EMP_OUT)).toHaveLength(1);
  expect(who()).toBe("");
  expect(document.querySelector("h2").textContent).toBe("How would you like to continue?");
  expect(region("say")).toBe("Signed out.");
  const asked = server.sent(EMP_SESSION).length;
  await wait(5 * MIN);
  expect(server.sent(EMP_SESSION)).toHaveLength(asked);     // the watch stopped
});

test.each([
  ["a server error", { status: 500, body: { detail: "Internal Server Error" } }],
  ["no answer", NETWORK],
  ["a refusal", { status: 403, body: { detail: "CSRF check failed" } }],
])("%s keeps the user signed in and says so", async (_why, answer) => {
  await employee({ [EMP_OUT]: answer });
  await signOut();
  expect(region("oops")).toBe("Could not sign out - try again.");
  expect(who()).toBe("ann@example.test");
  expect(document.querySelector("h2").textContent).toBe("My training dashboard");
  const asked = server.sent(EMP_SESSION).length;
  await wait(MIN);
  expect(server.sent(EMP_SESSION).length).toBeGreaterThan(asked);   // still watched
});

test("refused because this browser is now another account's: that screen, nothing else", async () => {
  await employee({ [EMP_OUT]: { status: 409, body: {
    detail: "This browser is now signed in to another account.", code: "other_account" } } });
  await signOut();
  expect(server.sent(EMP_OUT)[0].headers["X-Portal-As"]).toBe("u1");
  expect(document.querySelector("h2").textContent).toBe("Signed in to another account");
  expect(who()).toBe("");
  expect(region("oops")).toBe("This browser is now signed in to another account.");
});

test("a busy server's own sentence is said, still signed in", async () => {
  await employee({ [EMP_OUT]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } });
  await signOut();
  expect(region("oops")).toBe("The server is busy - try again in a moment.");
  expect(who()).toBe("ann@example.test");
});

// (until FX100 the admin's watch went on under the link page, and its "Still there?" - whose Sign out ended the
// ADMIN session - came over the link's form; now the link page takes the tab over: N629)
test("a link page opened while an administrator is signed in: the admin's watch stops - no 'Still there?' over "
     + "the link's form, and nothing is signed out", async () => {
  await admin({ idleMin: 3, routes: {
    "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
    [ADM_OUT]: { body: { status: "signed_out" } } } });
  window.history.replaceState(null, "", "/#link=reset-token");
  window.dispatchEvent(new Event("hashchange"));
  await wait(200);
  expect(document.querySelector("h2").textContent).toBe("Choose a new password");
  await wait(MIN + 1000);                                   // was: the admin's "Still there?"
  expect(!!dialog() && dialog().open).toBe(false);
  expect(document.querySelector("h2").textContent).toBe("Choose a new password");
  expect(server.sent(ADM_OUT)).toHaveLength(0);
  expect(server.sent(EMP_OUT)).toHaveLength(0);
});

describe("a used link signs this browser out", () => {
  async function useLink(signOutAnswer) {
    server = portalServer({
      "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
      "POST /api/portal/account/link/complete": { body: { email: "ann@example.test" } },
      [EMP_OUT]: signOutAnswer });
    window.history.replaceState(null, "", "/#link=reset-token");
    page = loadPortal();
    page.App.boot();
    await wait(200);
    document.getElementById("np1").value = "four unrelated words here";
    document.getElementById("np2").value = "four unrelated words here";
    document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(document.querySelector("h2").textContent).toBe("Sign in");
  }

  test("signed out: sign in with the new password", async () => {
    await useLink({ body: { status: "signed_out" } });
    expect(region("say")).toBe("Your password is set - sign in with it.");
    expect(region("oops")).toBe("");
  });

  test("a sign-out that failed is said, not hidden", async () => {
    await useLink(NETWORK);
    expect(region("oops")).toMatch(/^Your password is set\. This browser may still be signed in/);
  });

  test("whoever is signed in here: that sign-out goes without the tab's account", async () => {
    await employee({
      "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
      "POST /api/portal/account/link/complete": { body: { email: "ann@example.test" } },
      [EMP_OUT]: { body: { status: "signed_out" } } });
    window.history.replaceState(null, "", "/#link=reset-token");
    window.dispatchEvent(new Event("hashchange"));
    await wait(200);
    document.getElementById("np1").value = "four unrelated words here";
    document.getElementById("np2").value = "four unrelated words here";
    document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(server.sent(EMP_OUT)[0].headers).not.toHaveProperty("X-Portal-As");
    expect(server.sent(EMP_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
  });
});

// A sign-out - or a session that ended - leaves nothing of the account on the
// page (6c review C3 / C4): no dialog open over the start page, no reset the
// administrator was asked for, no recovery codes or key the next person at
// this computer could still save or copy (Emp.downloadCodes from the console).
describe("a sign-out forgets what the page held (6c review C3 / C4)", () => {
  const ANN = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance", job_title: "Clerk",
                status: "active", hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false,
                onboarded: true, two_step: true, assignments: [] };
  const RESET = "POST /api/portal/admin/employees/e1/reset-two-step";
  const DETAIL = "GET /api/portal/admin/employees/e1";
  const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF"];
  const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["11", "01"],
                until: "2026-10-10T09:30:00+00:00" };
  const tap = async (text, root = document) => { button(text, root).click(); await wait(200); };
  const resetDialog = () => document.getElementById("reset-dlg");
  // an organisation administrator on Ann's page, the reset dialog open
  async function resetOpen(routes = {}) {
    await admin({ idleMin: 3, routes: {
      "GET /api/portal/admin/employees": { body: [ANN] }, [DETAIL]: { body: ANN },
      "GET /api/portal/admin/modules": { body: [] }, [ADM_OUT]: { body: { status: "signed_out" } }, ...routes } });
    await tap("Employees");
    await tap("View", document.querySelector("#admbody tbody tr"));
    await tap("Reset two-step sign-in");
    expect(resetDialog().open).toBe(true);
  }
  // "Still there?" opens over it; its Sign out (the page behind a modal is inert)
  async function signOutFromStillThere() {
    await wait(MIN + 1000);
    button("Sign out", dialog()).click();
    await wait(200);
  }

  test("Sign out over the reset dialog closes it: the start page can be reached", async () => {
    await resetOpen();
    await signOutFromStillThere();
    expect(server.sent(ADM_OUT)).toHaveLength(1);
    expect(resetDialog().open).toBe(false);
    expect(document.querySelector("h2").textContent).toBe("How would you like to continue?");
  });

  test("... and the reset it asked for is forgotten: nothing is sent for it, it cannot be asked again", async () => {
    await resetOpen({ [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } } });
    document.getElementById("rc").value = "123456";
    await signOutFromStillThere();
    await page.Adm.doReset();
    expect(server.sent(RESET)).toEqual([]);
    // another administrator signs in at this page: the employee the last one
    // was shown is not theirs to reset without opening that page themselves
    server.on(ADM_SESSION, session({ id: "pa-9", email: "boss2@acme.test", role: "org_admin", tenant_id: "T1" }));
    page.App.enter("admin");
    await wait(200);
    page.Adm.askReset("e1");
    expect(resetDialog().open).toBe(false);
  });

  test("a reset answered after the sign-out changes nothing on the start page", async () => {
    let answer;
    await resetOpen({ [RESET]: () => new Promise((r) => { answer = r; }) });
    document.getElementById("rc").value = "123456";
    resetDialog().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    await signOutFromStillThere();
    const asked = server.sent(DETAIL).length;
    answer({ body: { id: "e1", email: ANN.email, two_step: false } });
    await wait(200);
    expect(server.sent(DETAIL)).toHaveLength(asked);           // the page is not read again
    expect(document.querySelector("h2").textContent).toBe("How would you like to continue?");
    expect(region("say")).toBe("Signed out.");
  });

  test("... nor is a refusal answered after it said over the start page", async () => {
    let answer;
    await resetOpen({ [RESET]: () => new Promise((r) => { answer = r; }) });
    document.getElementById("rc").value = "000000";
    resetDialog().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    await signOutFromStillThere();
    answer({ status: 403, body: { detail: "That code is not right.", code: "wrong_code" } });
    await wait(200);
    expect(region("oops")).toBe("");
    expect(region("say")).toBe("Signed out.");
  });

  test("a session that ended: the reset its dialog asked for is forgotten too", async () => {
    await resetOpen({ "POST /api/portal/admin/auth/logout": { status: 204 },
                      [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } } });
    document.getElementById("rc").value = "123456";
    server.on(ADM_SESSION, { status: 401, body: { detail: "You were signed out.", code: "signed_out" } });
    await wait(MIN + 1000);                                    // the next poll hears it
    expect(document.querySelector("h2").textContent).toBe("You are signed out");
    expect(resetDialog().open).toBe(false);
    await page.Adm.doReset();
    expect(server.sent(RESET)).toEqual([]);
  });

  // the employee's own recovery codes and the new app's key
  async function twoStepPage(routes) {
    await employee({ "GET /api/portal/two-step": { body: { recovery_codes_left: 10 } },
                     [EMP_OUT]: { body: { status: "signed_out" } }, ...routes });
    await wait(200);
    await tap("Two-step sign-in");
  }
  function sendCode(id) {
    document.getElementById(id).value = "123456";
    document.querySelector("#empbody form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(200);
  }

  test("new recovery codes on screen at sign-out cannot be saved or copied afterwards", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    URL.createObjectURL = vi.fn(() => "blob:codes");
    URL.revokeObjectURL = vi.fn();
    try {
      await twoStepPage({ "POST /api/portal/two-step/recovery-codes": { body: { recovery_codes: CODES } } });
      await tap("Make new recovery codes");
      await sendCode("ts-renew");
      expect(document.querySelector("#empbody ul.codes")).not.toBeNull();
      await signOut();
      expect(who()).toBe("");
      page.Emp.downloadCodes();
      await page.Emp.copyCodes();
      expect(URL.createObjectURL).not.toHaveBeenCalled();
      expect(writeText).not.toHaveBeenCalled();
    } finally {
      delete URL.createObjectURL;
      delete URL.revokeObjectURL;
      delete navigator.clipboard;
    }
  });

  test("the new app's key on screen at sign-out cannot be copied afterwards", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    try {
      await twoStepPage({ "POST /api/portal/two-step/replace/start": { body: KEY } });
      await tap("Change authenticator app");
      await sendCode("ts-replace");
      expect(document.getElementById("ts-key").textContent).toBe(KEY.secret);
      await signOut();
      await page.Emp.copyKey();
      expect(writeText).not.toHaveBeenCalled();
    } finally {
      delete navigator.clipboard;
    }
  });

  test("a count of recovery codes answered after the sign-out says nothing over the start page", async () => {
    let answer;
    await twoStepPage({ "GET /api/portal/two-step": () => new Promise((r) => { answer = r; }) });
    await signOut();
    answer({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    await wait(200);
    expect(region("oops")).toBe("");
    expect(region("say")).toBe("Signed out.");
  });

  test("... nor after the session ended", async () => {
    URL.createObjectURL = vi.fn(() => "blob:codes");
    URL.revokeObjectURL = vi.fn();
    try {
      await twoStepPage({ "POST /api/portal/two-step/recovery-codes": { body: { recovery_codes: CODES } },
                          [EMP_OUT]: { status: 204 } });
      await tap("Make new recovery codes");
      await sendCode("ts-renew");
      server.on(EMP_SESSION, { status: 401, body: { detail: "You were signed out.", code: "signed_out" } });
      await wait(30 * MIN);
      expect(document.querySelector("h2").textContent).toBe("You are signed out");
      page.Emp.downloadCodes();
      expect(URL.createObjectURL).not.toHaveBeenCalled();
    } finally {
      delete URL.createObjectURL;
      delete URL.revokeObjectURL;
    }
  });
});
