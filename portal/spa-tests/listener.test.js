// Phase 8, the portal plan's item 14: the page's one delegated listener (start.js), behaviour-tested. Every action of
// the page is a `data-act` the page built itself, carrying this load's random token (`data-n`): markup that came from
// anywhere else - a server's words, a lesson's HTML - can call nothing (the Phase 3b security review). A `data-act`
// naming no function of the page does nothing; a busy button (its own action still on its way) refuses a second
// press; a form is sent only by the page's own listener, the same rules. The navigation and the session-expired
// paths have their own page tests (sign-out, ended, still-there, poll, other-account-late).
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const SYNC = "POST /api/portal/admin/sync";
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                          "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// a button of the page's own form, with `n` as its token
function planted(act, n, { tag = "button", args } = {}) {
  const el = document.createElement(tag);
  el.dataset.act = act;
  if (n !== undefined) el.dataset.n = n;
  if (args) el.dataset.args = args;
  el.textContent = "Planted";
  $("view").appendChild(el);
  return el;
}

describe("the page's one listener (item 14)", () => {
  test("an action without this load's token does nothing - none, another's, an old one", async () => {
    await admin({ [SYNC]: { body: { synced: 0, changed: 0, not_on_roster: 0, unreachable: 0 } } });
    for (const n of [undefined, "", "0123456789abcdef", `${page.NONCE}x`]) {
      planted("Adm.sync", n).click();
      await wait(200);
    }
    expect(server.sent(SYNC)).toHaveLength(0);
    $("view").querySelector('[data-act="Adm.sync"]').click();          // the page's own button: it works
    await wait(200);
    expect(server.sent(SYNC)).toHaveLength(1);
  });

  test("an action naming no function of the page does nothing - and throws nothing", async () => {
    await admin();
    const errors = [];
    const heard = (ev) => errors.push(ev.error);
    window.addEventListener("error", heard);
    // "Adm.sync.x": three parts - not "Adm.sync" (the sync would be sent: no answer is set up for it here);
    // "App.state": a name App holds that is no function
    for (const act of ["Adm.nothing", "Nobody.sync", "App", "Adm.mine.x", "Adm.sync.x", "Adm.__proto__", "App.state",
                       "", "."]) {
      planted(act, page.NONCE).click();
      await wait(0);
    }
    window.removeEventListener("error", heard);
    expect(errors).toEqual([]);
    expect(server.requests.filter((r) => r.method !== "GET")).toEqual([]);
  });

  test("a name the page's objects only inherit is no action of the page - a builtin is never called", async () => {
    await admin();
    const assign = vi.spyOn(Object, "assign");
    // the listener's table of the page's objects is a plain object: its `constructor` is Object itself
    planted("constructor.assign", page.NONCE, { args: "[{}, {\"a\": 1}]" }).click();
    await wait(0);
    expect(assign).not.toHaveBeenCalled();
    const form = document.createElement("form");
    form.dataset.n = page.NONCE;
    form.dataset.submit = "constructor.assign";
    $("view").appendChild(form);
    form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    expect(assign).not.toHaveBeenCalled();
  });

  test("a name App, Emp or Adm only inherits is no action either - by click or by form", async () => {
    await admin();
    const inherited = vi.spyOn(Object.prototype, "propertyIsEnumerable");
    // a call made on one of the page's three objects - only the listener would make one
    const onPage = () => inherited.mock.contexts.filter((self) => [page.App, page.Emp, page.Adm].includes(self));
    for (const obj of ["App", "Emp", "Adm"]) {
      planted(`${obj}.propertyIsEnumerable`, page.NONCE, { args: "[\"marker\"]" }).click();
      await wait(0);
    }
    expect(onPage().length).toBe(0);
    const form = document.createElement("form");
    form.dataset.n = page.NONCE;
    form.dataset.submit = "Emp.propertyIsEnumerable";
    $("view").appendChild(form);
    form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    expect(onPage().length).toBe(0);
  });

  test("a busy button refuses a second press while its action is on its way, and takes presses again after",
    async () => {
      const held = deferred();
      await admin({ [SYNC]: [() => held.promise, { body: { synced: 0, changed: 0, not_on_roster: 0, unreachable: 0 } }] });
      const sync = $("view").querySelector('[data-act="Adm.sync"]');
      sync.click();
      sync.click();
      sync.click();
      expect(sync.getAttribute("aria-disabled")).toBe("true");
      expect(server.sent(SYNC)).toHaveLength(1);
      held.resolve({ body: { synced: 0, changed: 0, not_on_roster: 0, unreachable: 0 } });
      await wait(400);
      expect(sync.hasAttribute("aria-disabled")).toBe(false);              // the pressed button freed
      const again = $("view").querySelector('[data-act="Adm.sync"]');       // the overview drawn again
      expect(again.hasAttribute("aria-disabled")).toBe(false);
      again.click();
      await wait(200);
      expect(server.sent(SYNC)).toHaveLength(2);
    });

  test("a form without this load's token is not sent; the page's own is - and never as a real post", async () => {
    const LOGIN = "POST /api/portal/auth/login";
    server = portalServer({ "GET /api/portal/auth/session": { status: 401, body: { detail: "Sign in.", code: "signed_out" } },
                            [LOGIN]: { status: 401, body: { detail: "Incorrect email or password." } },
                            ...employeePages() });
    page = loadPortal();
    page.App.boot();
    await wait(200);
    page.App.enter("employee");
    await wait(200);
    const form = $("view").querySelector('form[data-submit="Emp.doLogin"]');
    expect(form).not.toBeNull();
    const fill = (f) => {                                  // its fields filled: only the token can stop it
      f.querySelector('input[type="email"]').value = "ann@example.test";
      f.querySelector('input[type="password"]').value = "a password";
    };
    const copy = form.cloneNode(true);
    copy.dataset.n = "0123456789abcdef";
    fill(copy);
    $("view").appendChild(copy);
    const sent = new Event("submit", { cancelable: true, bubbles: true });
    copy.dispatchEvent(sent);
    await wait(200);
    expect(sent.defaultPrevented).toBe(true);                           // never a real form post
    expect(server.requests.filter((r) => r.method === "POST")).toEqual([]);
    copy.remove();
    fill(form);
    const own = new Event("submit", { cancelable: true, bubbles: true });
    form.dispatchEvent(own);
    await wait(200);
    expect(own.defaultPrevented).toBe(true);
    expect(server.sent(LOGIN)).toHaveLength(1);                         // the page's own form: sent
  });
});
