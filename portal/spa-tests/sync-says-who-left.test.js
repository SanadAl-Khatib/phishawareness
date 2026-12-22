// What a sync did to accounts, and what it left to do, said after "Run sync & escalation now" (design call N3835). The
// page said only "2 not on the staff list": not that an account was closed, that a password was set aside, or that
// nobody was closed because most of the list was missing, which is what the wrong tenant ID looks like. What was done
// is a note; what is left to do stays in the status line, with the server's own reason.
import { buttonsIn, loadPortal, portalServer, region, session, unloadPortal, wait, withF8 } from "./harness.js";

const MOST = "More than half of the accounts are not on the staff list, or have another record there, so nobody was closed "
  + "- is the tenant ID in Settings the right one?";
const NUL = "A text for them holds a NUL character (0x00), which cannot be stored or used - the server log says where.";
// the server's answer (remediation._sync_all, leavers.close_removed) with nothing to tell
const NOTHING = { synced: 40, changed: 0, not_on_roster: 0, unreachable: 0, not_synced: 0, reset: 0, record_changed: 0,
                  closed: 0, address_changed: 0, not_closed: 0, not_closed_why: null, no_onboarding_module: 0, results: [] };
const departed = (n) => Array.from({ length: n }, (_, i) => ({ email: `p${i}@acme.test`, actions: ["departed"] }));
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
// what the status line and the toast say after a sync that answered this
async function said(answer) {
  server = portalServer({
    "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" }),
    "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 40, modules: 1, flagged: [], recent_tickets: [],
                                                pending_escalations: [] } },
    "POST /api/portal/admin/sync": { body: { ...NOTHING, ...answer } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  buttonsIn(document.getElementById("view")).find((b) => b.dataset.act === "Adm.sync").click();
  await wait(200);
  return [region("say"), region("toast")];
}

describe("what was done is a note", () => {
  test.each([
    ["nothing", {}, "Synced 40 employees, 0 change(s)."],
    ["one account closed, by the mark or by the list", { changed: 1, results: departed(1) },
      "Synced 40 employees, 1 change(s) - 1 account closed."],
    ["accounts closed, one opened again, two linked", { changed: 5, closed: 1, reset: 1, record_changed: 2, not_on_roster: 1,
      results: departed(2) }, "Synced 40 employees, 5 change(s) - 2 accounts closed; 1 account waits for a new password; "
      + "2 accounts linked to a new staff record."],
    ["two for whom a new password is due", { changed: 2, reset: 2 },
      "Synced 40 employees, 2 change(s) - 2 accounts wait for a new password."],
  ])("%s", async (_, answer, words) => {
    expect(await said(answer)).toEqual(["", withF8(words)]);
  });
});

describe("what is left to do stays in the status line", () => {
  test.each([
    ["not closed, and why", { not_on_roster: 25, not_closed: 25, not_closed_why: MOST },
      `Synced 40 employees, 0 change(s) - 25 not on the staff list and still open. ${MOST}`],
    ["one closed, one still open", { changed: 1, closed: 1, not_on_roster: 2, not_closed: 1, results: departed(1),
      not_closed_why: "An account that was never linked to a staff record is not closed by a sync." },
      "Synced 40 employees, 1 change(s) - 1 account closed; 1 not on the staff list and still open. An account that was "
      + "never linked to a staff record is not closed by a sync."],
    ["another address in PhishAwareness", { not_on_roster: 1, address_changed: 1 },
      "Synced 40 employees, 0 change(s) - 1 with another address in PhishAwareness (see Activity)."],
    ["no onboarding to give", { no_onboarding_module: 2 },
      "Synced 40 employees, 0 change(s) - 2 waiting for an onboarding module (make one under Modules)."],
    ["both reasons, each after its own count", { not_on_roster: 25, not_closed: 25, not_closed_why: MOST, not_synced: 1,
      results: [{ email: "b@acme.test", actions: ["not_synced"], why: NUL }] },
      `Synced 40 employees, 0 change(s) - 25 not on the staff list and still open; 1 could not be synced. ${NUL} ${MOST}`],
  ])("%s", async (_, answer, words) => {
    expect(await said(answer)).toEqual([words, ""]);
  });

  test("a reason that is no text is not said, and markup goes in as text", async () => {
    expect((await said({ not_on_roster: 1, not_closed: 1, not_closed_why: { a: 1 } }))[0])
      .toBe("Synced 40 employees, 0 change(s) - 1 not on the staff list and still open.");
    unloadPortal();
    expect((await said({ not_on_roster: 1, not_closed: 1, not_closed_why: "<b>why</b>" }))[0]).toContain("<b>why</b>");
    expect(document.querySelector("#say b")).toBeNull();
  });
});
