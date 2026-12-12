// Phase 8 chat 59, item 8 - S58-1's twin, checked: in the console, an account link pasted into a covered page and then
// cancelled drew the account's pages again from memory, with no answer from the server (the security review's S58-1).
// The portal page: a link pasted into a covered tab leaves the account (linkTakesOver: its watch, its dialogs, the
// tab's account - the rail emptied, so no page of it can be chosen; Emp's answers land nowhere - pageRun; Adm.forget),
// and its own screen takes the cover away (R4). Pinned here: every way out of the link's page - its "Go to sign in",
// the sign-in form's "Back to the start page", the start page's "I'm an employee" - shows nothing of the account that
// was covered until the server answers: the kept dashboard data (Emp's cache) is never drawn from memory; the
// dashboard comes back only through the session's 200 and a fresh read.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const INSPECT = "POST /api/portal/account/link/inspect";
const ME = "GET /api/portal/me";
const ACCOUNT = "kept.secret@example.test";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
const nothingOfIt = () => {
  expect(document.body.textContent).not.toContain(ACCOUNT);
  expect(document.body.textContent).not.toContain("My training");
  expect($("sideNav").querySelectorAll("button")).toHaveLength(0);     // no page of the account can be chosen
};
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

test("a link pasted into a covered tab: its page, then every way out of it, shows nothing of the covered account "
  + "until the server's 200 and a fresh read", async () => {
  server = portalServer({ [SESSION]: session({ email: ACCOUNT }), ...employeePages({ email: ACCOUNT }),
                          [INSPECT]: { status: 400, body: { detail: "This link has expired or was already used." } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(document.querySelector("#view h1").textContent).toBe("My training");
  expect(document.body.textContent).toContain(ACCOUNT);
  const reads = server.sent(ME).length;
  server.on(SESSION, () => new Promise(() => {}));             // covered, its question not answered
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect(covered()).toBe(true);
  history.replaceState(null, "", "#link=tok-x");               // pasted into the address bar
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  await wait(200);
  expect(covered()).toBe(false);                               // its own screen in the account's place (R4)
  expect(document.querySelector("#view h1").textContent).toBe("This link cannot be used");
  nothingOfIt();
  button("Go to sign in").click();
  await wait(200);
  expect(document.querySelector("#view h1").textContent).toBe("Sign in");
  nothingOfIt();
  button("Back to the start page").click();
  await wait(200);
  nothingOfIt();
  const answer = deferred();
  server.on(SESSION, () => answer.promise);
  [...document.querySelectorAll(".choose button")].find((b) => b.textContent.includes("I'm an employee")).click();
  await wait(200);
  nothingOfIt();                                               // asked, not answered: nothing drawn from memory
  expect(server.sent(ME)).toHaveLength(reads);
  answer.resolve(session({ email: ACCOUNT })());
  await wait(200);
  expect(server.sent(ME).length).toBeGreaterThan(reads);       // the dashboard read again, not drawn from what was kept
  expect(document.querySelector("#view h1").textContent).toBe("My training");
});
