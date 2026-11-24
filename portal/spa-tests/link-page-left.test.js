// FX65 (agent D's own find, logged in FX12): an answer for the account a tab shows that comes once a link page has
// taken the tab over (#link=... - an activation, a confirmation, a reset; also pasted into a tab that is open) lands
// nowhere. The link page left the account's pages without moving the page's sign-in counter (FX37's pageRun:
// forget() moves it - and forget() would drop the link's own token and the address): ann's dashboard, still on its
// way, was drawn over the link's password form - and over the sign-in form once the password was set there (the
// account signed out by it).
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ME = "GET /api/portal/me";
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acknowledged: false, body_html: "", file_name: null };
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
// ann on her Policies page; "I have read and agree" - the dashboard is read again, its /me held; then a link page
async function linkOverADashboardOnItsWay(routes = {}) {
  const held = deferred();
  const pages = employeePages();
  server = portalServer({ "GET /api/portal/auth/session": session(), ...pages,
                          "GET /api/portal/policies": { body: [POLICY] }, [ME]: [pages[ME], () => held.promise],
                          "POST /api/portal/policies/p1/ack": { body: { status: "ok" } },
                          "POST /api/portal/account/link/inspect": { body: { purpose: "reset",
                                                                             email: "ann@example.test" } },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const tab = [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim().startsWith("Policies"));
  tab.click();
  await wait(200);
  [...$("view").querySelectorAll("button")].find((b) => b.textContent === "I have read and agree").click();
  await wait(200);
  window.location.hash = "#link=tok-123";                           // the link pasted into this open tab
  await wait(200);
  expect(heading()).toBe("Choose a new password");
  return held;
}

describe("an answer of the account a link page took the tab from lands nowhere (FX65)", () => {
  test("over the link's password form", async () => {
    const held = await linkOverADashboardOnItsWay();
    held.resolve(employeePages()[ME]);                              // ann's dashboard, at last
    await wait(200);
    expect(heading()).toBe("Choose a new password");                // was: My training dashboard
    expect($("np1")).not.toBeNull();
  });

  test("over the sign-in form, once the password is set there", async () => {
    const held = await linkOverADashboardOnItsWay({
      "POST /api/portal/account/link/complete": { body: { email: "ann@example.test" } },
      "POST /api/portal/auth/logout": { status: 204 } });
    $("np1").value = "four unrelated words here";
    $("np2").value = "four unrelated words here";
    $("np1").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(heading()).toBe("Sign in");
    held.resolve(employeePages()[ME]);
    await wait(200);
    expect(heading()).toBe("Sign in");                              // was: My training dashboard
    expect($("who").textContent).toBe("");
  });
});
