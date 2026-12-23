// Phase 8, chat 56 (agent D12; the brief's section 9 - the servers' `3e6fd37`, S11's N2015 with the manager's N1816):
// the portal's sync passes over the ONE person whose sync met a text it cannot store (a NUL - their record in
// PhishAwareness, or a text kept from before) and syncs everyone else. Its answer counts them (`not_synced`) and names
// each among its results, with the action "not_synced" and the server's own `why`. The page said none of it: "Synced
// 3 employees, 1 change(s)." came as a "done" toast. Now how many could not be synced is said in the status line - the
// line that stays, as "PhishAwareness could not be asked about 1" is - and then why, in the server's words, each once
// (N1964); nothing new when the count is 0, absent or no count at all (N1965). (The answer as the server gives it: its
// test `nul_cases.a_person_whose_record_holds_a_nul_is_not_synced_and_the_rest_are` at `ff0c526`.)
import { deferred, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait, withF8 }
  from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const READS = {
  [OVERVIEW_READ]: { body: { by_status: {}, employees: 3, modules: 1, flagged: [], recent_tickets: [],
                             pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] },
  "POST /api/portal/admin/auth/logout": { status: 204 },
};
const SYNC = "POST /api/portal/admin/sync";
const BUSY_WORDS = "The server is busy - try again in a moment.";
// the server's sentence for a person its sync passed over (`remediation.NOT_SYNCED` at `ff0c526`)
const WHY = "A text for them holds a NUL character (0x00), which cannot be stored or used - the server log says where.";
const passedOver = (email, why = WHY) => ({ email, actions: ["not_synced"], why });
// Ann synced with no change, Bob passed over, Cat closed (she left): the server's own case
const answer = (extra = {}) => ({ body: { synced: 3, changed: 1, not_on_roster: 0, unreachable: 0, not_synced: 1,
                                          results: [{ email: "ann@acme.test", actions: [] },
                                                    passedOver("bob@acme.test"),
                                                    { email: "cat@acme.test", actions: ["departed"] }],
                                          ...extra } });
// (that Cat's account was closed is said too since chat 75: sync-says-who-left.test.js)
const SAID = `Synced 3 employees, 1 change(s) - 1 account closed; 1 could not be synced. ${WHY}`;
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const runSync = () => press($("view").querySelector('[data-act="Adm.sync"]'));
const rail = (name) => press([...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name));
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// said in the status line, and still said long after - never a toast (the line stays until the next message)
async function stays(words) {
  expect(region("say")).toBe(words);
  expect(region("toast")).toBe("");
  expect($("toasts").querySelectorAll(".toast")).toHaveLength(0);
  await wait(10_000);
  expect(region("say")).toBe(words);
}
// nothing new: the sync's "done" toast as before (the tab's first toast - with how to reach its Dismiss, N1959)
function asBefore(words = "Synced 3 employees, 0 change(s).") {
  expect(region("toast")).toBe(withF8(words));
  expect(region("say")).toBe("");
}

describe("the people the sync passed over (N1816): how many, and why - in the line that stays", () => {
  test("one passed over: the count and the server's why, in the status line - and it stays", async () => {
    await admin({ [SYNC]: answer() });
    await runSync();
    await stays(SAID);
  });

  test("beside the other two counts: the passed-over last, then why - once for two people; a why the results give "
    + "for another action (PhishAwareness not asked) is not said", async () => {
    await admin({ [SYNC]: answer({ synced: 6, not_on_roster: 2, unreachable: 1, not_synced: 2, results: [
      passedOver("bob@acme.test"),
      { email: "dan@acme.test", actions: ["pa_unreachable"], why: "PhishAwareness did not answer (timed out)." },
      passedOver("eve@acme.test"),
      { email: "fay@acme.test", actions: ["not_on_roster"] }, { email: "gus@acme.test", actions: ["not_on_roster"] },
      { email: "ann@acme.test", actions: ["floor_pushed"] }] }) });
    await runSync();
    await stays("Synced 6 employees, 1 change(s) - 2 not on the staff list; PhishAwareness could not be asked about 1; "
      + `2 could not be synced. ${WHY}`);
  });

  test("two reasons: each said once, in the order the answer gives them", async () => {
    const OTHER = "Their record in PhishAwareness could not be read.";
    await admin({ [SYNC]: answer({ changed: 0, not_synced: 3, results: [
      passedOver("ann@acme.test"), passedOver("bob@acme.test", OTHER), passedOver("cat@acme.test")] }) });
    await runSync();
    await stays(`Synced 3 employees, 0 change(s) - 3 could not be synced. ${WHY} ${OTHER}`);
  });

  test.each([
    ["no results", undefined],
    ["results that are not a list", { bob: passedOver("bob@acme.test") }],
    ["an empty result", [null]],
    ["a result with no actions", [{ email: "bob@acme.test", why: WHY }]],
    ["actions that are not a list", [{ email: "bob@acme.test", actions: "not_synced", why: WHY }]],
    ["no why", [{ email: "bob@acme.test", actions: ["not_synced"] }]],
    ["a why that is not text", [passedOver("bob@acme.test", 42)]],
    ["an empty why", [passedOver("bob@acme.test", "")]],
  ])("no why the page can read (%s): the count alone - still in the line that stays", async (_, results) => {
    await admin({ [SYNC]: answer({ results }) });
    await runSync();
    await stays("Synced 3 employees, 1 change(s) - 1 could not be synced.");
  });
});

describe("nothing new when none was passed over", () => {
  test.each([["0", 0], ["absent - an answer from before N1816", undefined]])(
    "the count %s: a \"done\" toast, as before", async (_, n) => {
      await admin({ [SYNC]: answer({ changed: 0, not_synced: n, results: [{ email: "ann@acme.test", actions: [] }] }) });
      await runSync();
      asBefore();
    });

  // the house reads a count in an answer as a whole number (admin.js's `left`, `sessions_ended`): any other is none
  test.each([["a text", "1"], ["a fraction", 1.5], ["below 0", -1], ["null", null], ["true", true]])(
    "a count the page cannot read (%s) is no count: nothing new", async (_, n) => {
      await admin({ [SYNC]: answer({ changed: 0, not_synced: n, results: [passedOver("bob@acme.test")] }) });
      await runSync();
      asBefore();
    });
});

describe("wherever the sync's result is said, the passed-over are in it", () => {
  test("the overview read again after the sync fails: its card leads with them, and its one alert says them first "
    + "(N1011)", async () => {
    await admin({ [SYNC]: answer() });
    server.on(OVERVIEW_READ, { status: 503, body: { detail: BUSY_WORDS } });
    await runSync();
    expect(text($("view").querySelector("h1"))).toBe("The overview could not be loaded");
    expect(text($("admbody").querySelector("p"))).toBe(SAID);
    expect(region("oops")).toBe(`${SAID} The overview could not be loaded: ${BUSY_WORDS}`);
    expect(region("say")).toBe("");
  });

  test("its page left while it ran: said in the line on the page chosen - and it stays", async () => {
    const held = deferred();
    await admin({ [SYNC]: () => held.promise });
    await runSync();
    await rail("Employees");
    held.resolve(answer());
    await wait(200);
    expect(text($("view").querySelector("h1"))).toBe("Employees");
    await stays(SAID);
  });

  test("the sign-in ended while the overview was read again: the end screen's note says them (N1817)", async () => {
    await admin({ [SYNC]: answer() });
    server.on(OVERVIEW_READ, signedOut("idle", "Ended for idling."));
    await runSync();
    expect(text($("view").querySelector("h1"))).toBe("You are signed out");
    expect(region("toast")).toBe(withF8(SAID));
    expect(region("say")).toBe("");
  });
});
