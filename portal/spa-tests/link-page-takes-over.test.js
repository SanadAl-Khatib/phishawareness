// FX100 (the front re-review's O1, FX65's neighbour; the manager's N629): a link page (#link=... - an activation, a
// confirmation, a reset - opened in a tab that is signed in) takes the tab over COMPLETELY. FX65 moved Emp's page
// counter, but App's session watch went on for the account the tab had left - an end it heard replaced the link's
// password form with "You are signed out" (and forgot the link's token, already gone from the address bar), and so
// did a late 401 or 409 of a request sent for that account (App.api's own epoch never moved); its "Still there?", a
// question for its code and its dialogs stayed open over the form, and the header still named it. Now the watch stops,
// the epoch moves (an answer for that account lands nowhere), its dialogs, its question and its outside line go, and
// the header names no one - its sign-in stays in the browser (the link's own "Save my password" signs out here).
import {
  MIN, deferred, dialog, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const HISTORY = "GET /api/portal/history";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const INSPECT = "POST /api/portal/account/link/inspect";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve "
  + "it. Your administrators have been told.";
const outside = { status: 401, body: { detail: OUTSIDE, code: "outside_country" } };
const SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const paused = { status: 401, body: { detail: SENTENCE, code: "confirm_again" } };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ENTRY = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
                network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
                reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
// the link's own answer, and the sign-outs a signed-out screen would send (answered, so an old page's RED is its
// screen, not an unexpected request)
const LINK = { [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } },
               [EMP_OUT]: { status: 204 }, [ADM_OUT]: { status: 204 } };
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
const heading = () => $("view").querySelector("h2").textContent;
const open = (d) => !!d && d.open;
async function tap(label) {
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim().startsWith(label));
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// ann signed in on her dashboard
async function ann(routes = {}, { idleMin = 30 } = {}) {
  server = portalServer({ [EMP_SESSION]: session({ idleMin }), ...employeePages(), ...LINK, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
// an organisation administrator signed in, on the overview
async function administrator(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          [REVIEW]: { body: { entries: [ENTRY], time_zone: null } }, ...LINK, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// bob's reset link pasted into this open tab
async function linkPasted() {
  window.location.hash = "#link=tok-123";
  await wait(200);
  expect(heading()).toBe("Choose a new password");
  expect($("np1")).not.toBeNull();
}

describe("a link page takes the tab over completely (FX100, N629)", () => {
  test("the watch of the account the tab has left stops: an end it would hear never replaces the link's form",
    async () => {
      await ann({ [EMP_SESSION]: [session()(), session()(), signedOut("idle", "Signed out after a while.")] });
      await linkPasted();
      const asked = server.sent(EMP_SESSION).length;                // the tab's check and the watch's first poll
      await wait(5 * MIN);
      expect(server.sent(EMP_SESSION)).toHaveLength(asked);         // was: polled on, and heard the end
      expect(heading()).toBe("Choose a new password");              // was: You are signed out
      expect($("np1")).not.toBeNull();
      expect(region("oops")).toBe("");
    });

  test.each([
    ["an end (401)", signedOut("idle", "Signed out after a while.")],
    ["another account (409)", { status: 409, body: { detail: "This browser is now signed in to another account.",
                                                     code: "other_account" } }],
  ])("%s heard late for a request of the account the tab has left lands nowhere", async (_, answer) => {
    const held = deferred();
    await ann({ [HISTORY]: () => held.promise });
    await tap("History");                                            // ann's history: on its way
    await linkPasted();
    held.resolve(answer);
    await wait(200);
    expect(heading()).toBe("Choose a new password");                // was: that account's screen
    expect($("np1")).not.toBeNull();
    expect(region("oops")).toBe("");
    expect(server.sent(EMP_OUT)).toHaveLength(0);
  });

  test("a question for its code is over: the dialog goes, the request it held ends quietly", async () => {
    await ann({ [HISTORY]: paused });
    await tap("History");                                            // paused for ann's code
    expect(open($("confirm-dlg"))).toBe(true);
    await linkPasted();
    expect(open($("confirm-dlg"))).toBe(false);                      // was: open over the link's form
    await wait(MIN);
    expect(server.sent(HISTORY)).toHaveLength(1);                    // never sent again
    expect(heading()).toBe("Choose a new password");
  });

  test("its 'Still there?' goes, and does not come back", async () => {
    await ann({}, { idleMin: 3 });
    await wait(MIN + 1000);                                          // two minutes before ann's idle end
    expect(open(dialog())).toBe(true);
    await linkPasted();
    expect(open(dialog())).toBe(false);                              // was: open over the link's form
    await wait(5 * MIN);
    expect(open(dialog())).toBe(false);
    expect(heading()).toBe("Choose a new password");
  });

  test("the outside line said for that account goes - also when the link itself cannot be used", async () => {
    // (a link checked fine took the line away before too: its own request went through - N192's rule)
    await ann({ [HISTORY]: outside, [INSPECT]: { status: 400, body: { detail: "This link has expired." } } });
    await page.App.api("/api/portal/history").catch(() => {});
    await wait(200);
    expect(region("outside")).toBe(OUTSIDE);
    window.location.hash = "#link=tok-123";
    await wait(200);
    expect(heading()).toBe("This link cannot be used");
    expect(region("outside")).toBe("");                              // was: ann's refusal still said
  });

  test("the header names no one: the link's form is no page of the account the tab has left", async () => {
    await ann();
    expect($("who").textContent).toBe("ann@example.test");
    await linkPasted();
    expect([$("who").textContent, $("until").textContent]).toEqual(["", ""]);   // was: ann, her end
    expect($("logoutBtn").classList.contains("hidden")).toBe(true);
  });

  test.each([["employee", EMP_SESSION], ["admin", ADM_SESSION]])(
    "afterwards the start page's %s choice asks as whoever is signed in now - not as the account the tab left",
    async (kind, path) => {
      if (kind === "employee") await ann();
      else await administrator();
      await linkPasted();
      const before = server.sent(path).length;
      await page.App.enter(kind);                                    // as "I'm an employee / administrator" does
      await wait(200);
      // its check (the watch's polls after it go as the account it found)
      expect(server.sent(path)[before].headers).not.toHaveProperty("X-Portal-As");   // was: the left account's id
    });

  test("an administrator's Allow still on its way lands nowhere: nothing more is asked or said", async () => {
    const held = deferred();
    await administrator({ [ALLOW]: () => held.promise });
    await tap("Activity");
    await tap("Allow until");
    $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    await linkPasted();
    const read = server.sent(REVIEW).length;
    held.resolve({ body: { status: "allowed", allowance: { id: "a1", scope: "listed", countries: ["US"],
                                                           until: "2026-11-27T00:00:00+00:00",
                                                           granted_by: "boss@acme.test" } } });
    await wait(400);
    expect(server.sent(REVIEW)).toHaveLength(read);                  // the lists not read again for it
    expect([region("say"), region("oops")]).toEqual(["", ""]);
    expect(heading()).toBe("Choose a new password");
  });

  test("an administrator with Allow until open: the dialog goes, the watch stops, nothing is signed out",
    async () => {
      await administrator();
      await tap("Activity");
      await tap("Allow until");
      expect(open($("allow-dlg"))).toBe(true);
      await linkPasted();
      expect(open($("allow-dlg"))).toBe(false);                      // was: open over the link's form
      const asked = server.sent(ADM_SESSION).length;
      await wait(5 * MIN);
      expect(server.sent(ADM_SESSION)).toHaveLength(asked);         // was: the admin's watch went on
      expect(open(dialog())).toBe(false);
      expect(server.sent(ADM_OUT)).toHaveLength(0);
      expect(server.sent(EMP_OUT)).toHaveLength(0);
      expect(heading()).toBe("Choose a new password");
    });
});
