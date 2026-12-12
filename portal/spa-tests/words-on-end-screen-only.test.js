// Phase 8, the security review's S56b-2 with the manager's N1817 (it narrows N1805): what a change did, said after its
// account had left the tab (C-3 - the change's re-read met the end, another account, a Sign out or a link page), was
// said on whatever screen followed while the tab showed no account - so after an explicit Sign out it came up on the
// start page, for whoever used the computer next ("Two-step sign-in was reset for ann@example.test - ..."), against
// logout()'s own rule (N1751: the next person at this computer is not shown what this account did); and on a link page,
// "Signed in to another account", the card "Your sign-in could not be checked" and a sign-in's own steps. Now it is said
// ONLY on the end screen the server's end drew - "You are signed out" - where the person who made the change still is;
// anywhere else it is not said at all. Said there, it goes when the tab moves on ("Sign in again").
import { buttonsIn, deferred, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait }
  from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const EMP_SESSION = "GET /api/portal/auth/session";
const RE_READ = "GET /api/portal/admin/employees/u1";
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, [RE_READ]: { body: ANN },
  "GET /api/portal/admin/modules": { body: [] }, "GET /api/portal/admin/policies": { body: [] },
  "POST /api/portal/admin/auth/logout": { status: 204 },
  "POST /api/portal/admin/employees/u1/reset-two-step": { body: { id: "u1", email: ANN.email, two_step: false } },
};
const RESET_WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
  + "again at their next sign-in.";
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  window.location.hash = "";
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => text($("view").querySelector("h1"));
const shownWords = () => [...$("toasts").querySelectorAll(".toast")].map((t) => t.querySelector("span").textContent);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label, root = $("view")) => press(buttonsIn(root).find((b) => text(b) === label));
const choose = (kind) => press($(kind === "employee" ? "choose-emp-t" : "choose-adm-t").closest("button"));
const submit = (root) => root.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true,
                                                                                      bubbles: true }));
// none of the words anywhere: not on the stack, not in the region a screen reader hears
function nothingSaid() {
  expect(shownWords()).toEqual([]);
  expect(region("toast")).toBe("");
}
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  expect(h1()).toBe("Overview");
}
// the reset of Ann's two-step sign-in goes through; its page is read again with `again`
async function reset(again) {
  await tap("Employees", $("sideNav"));
  await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
  server.on(RE_READ, again);
  await tap("Reset two-step sign-in");
  $("rc").value = "123456";
  submit($("reset-dlg"));
}
// ... its re-read held while the tab moves to another screen (`leave`), then answered
async function resetThenLeave(leave) {
  const held = deferred();
  await reset(() => held.promise);
  await wait(200);
  await leave();
  held.resolve({ body: { ...ANN, two_step: false } });
  await wait(400);
}
const signOut = () => press($("logoutBtn"));

describe("what a change did, after its account left, is said only on the end screen (S56b-2, N1817)", () => {
  test("an explicit Sign out: nothing on the start page - the next person at the computer is shown nothing of it",
    async () => {
      await admin();
      await resetThenLeave(signOut);
      expect(h1()).toBe("How would you like to continue?");
      nothingSaid();                                    // was: the reset's words, the employee's address with them
      await wait(10 * 60_000);
      nothingSaid();
    });

  test("a sign-in's steps on screen (after a Sign out, the next sign-in form): nothing", async () => {
    await admin();
    await resetThenLeave(async () => {
      await signOut();
      server.on(ADM_SESSION, signedOut());
      await choose("admin");
      expect(h1()).toBe("Administrator sign in");
    });
    expect(h1()).toBe("Administrator sign in");
    nothingSaid();
  });

  test("a link page: nothing", async () => {
    await admin({ "POST /api/portal/account/link/inspect": { status: 400, body: { detail: "This link has expired." } } });
    await resetThenLeave(async () => {
      window.location.hash = "#link=tok-123";
      await wait(200);
      expect(h1()).toBe("This link cannot be used");
    });
    expect(h1()).toBe("This link cannot be used");
    nothingSaid();
  });

  test("\"Signed in to another account\" (the browser is another account's now): nothing", async () => {
    await admin();
    await reset({ status: 409, body: { detail: "This browser is now signed in to another account.",
                                       code: "other_account" } });
    await wait(400);
    expect(h1()).toBe("Signed in to another account");
    nothingSaid();
  });

  test("the card \"Your sign-in could not be checked\": nothing", async () => {
    await admin();
    await resetThenLeave(async () => {
      await signOut();
      server.on(ADM_SESSION, BUSY);
      await choose("admin");
    });
    expect(h1()).toBe("Your sign-in could not be checked");
    nothingSaid();
  });

  test("the end screen the server's end drew: said there - and gone with \"Sign in again\"", async () => {
    await admin();
    await reset(signedOut("idle", "Ended for idling."));
    await wait(400);
    expect(h1()).toBe("You are signed out");
    expect(shownWords()).toEqual([RESET_WORDS]);
    expect(region("toast").startsWith(RESET_WORDS)).toBe(true);
    await tap("Sign in again");
    expect(h1()).toBe("Administrator sign in");
    nothingSaid();
  });
});
