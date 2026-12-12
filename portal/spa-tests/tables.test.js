// Phase 8, item 10a (the browser check after items 1-2: at 320 px the Employees, Policies and Modules pages scrolled
// the whole page sideways - 437, 216 and 269 px - WCAG 1.4.10): every table of the page sits in a box that scrolls
// sideways by itself (.table-scroll), so the page stays as wide as the screen and a dialog is centred on it. The
// box is a region a keyboard can reach and scroll (tabindex 0), named by the heading above it - or, where there is
// none (History), by its own words - as the Activity list's has been since 7a (D3).
import { SOURCE, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const OVERVIEW = { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ANN = { id: "e1", full_name: "Ann Example", email: "ann@example.test", department: "Sales", status: "active",
              risk_band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, two_step: true };
let server = null;

afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});

test("every table of the page is in a named, reachable box that scrolls by itself", () => {
  const tables = SOURCE.split("<table").length - 1;
  // each table opens with the box of App.scrollBox (the tidy step): named by a heading's id, or by its own words
  const boxes = [...SOURCE.matchAll(/\$\{App\.scrollBox\(\{(?:by:'([\w-]+)'|label:'([^']+)')\}\)\}<table/g)];
  expect(tables).toBe(9);
  expect(boxes).toHaveLength(tables);
  for (const [, id, words] of boxes) {
    if (id) expect(SOURCE.match(new RegExp(`id="${id}"`, "g"))).toHaveLength(1);
    else expect(words.length).toBeGreaterThan(0);
  }
});

test("the Employees list: its table scrolls in a region named \"Employees\"", async () => {
  vi.useFakeTimers();
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/employees": { body: [ANN] } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === "Employees").click();
  await wait(200);
  const box = $("admbody").querySelector("table").parentElement;
  expect([box.className, box.getAttribute("role"), box.getAttribute("tabindex")]).toEqual(["table-scroll", "region", "0"]);
  expect($(box.getAttribute("aria-labelledby")).textContent).toBe("Employees");
});
