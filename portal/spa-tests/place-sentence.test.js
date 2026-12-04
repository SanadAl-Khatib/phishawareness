// Phase 8, the portal plan's item 11 (the manager's N1507): a text that names a place names one that is there. The
// console's new layout moved Account out of the top right, into its side menu (on a phone: behind Menu); the
// administrator's Overview still sent them to "Account (top right)". The page's code names no top right now, and the
// Overview says where Account is - the same sentence as the console's and both servers' (WHERE_SECURITY).
import { SOURCE, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const WHERE = "In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});

test("the page's code names no place the console no longer has", () => {
  expect(SOURCE).not.toMatch(/top right/i);
  expect(SOURCE.split(WHERE)).toHaveLength(2);                          // the sentence, once
});

test("the administrator's Overview says where Security is in the console, in those words", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const note = [...document.querySelectorAll("#admbody p")].find((p) => p.textContent.startsWith("Your own sign-ins"));
  expect(note.textContent).toBe("Your own sign-ins to these pages - the devices and networks your account used - are "
    + `under Security in the PhishAwareness console. ${WHERE}`);
});
