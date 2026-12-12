// Phase 8, the portal's accessibility review RP5: a button repeated on every row or card says which one it belongs
// to - "View" for which employee, "Retire" for which policy or module, "Start" / "Continue" for which lesson, "I have
// read and agree" for which policy - by `aria-describedby` pointing at that row's or card's own name, as End and
// Forget on the Security page already do. A table's rows are headed by their name cell (`<th scope="row">`), and no
// header cell is empty: the buttons' column is named "Actions" for a screen reader. The look stays: a row's header
// cell is drawn as the other cells of its row (the style sheet's own rule, read below).
import { CSS, SOURCE, buttonsIn, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const person = (id, full_name) => ({ id, full_name, email: `${id}@example.test`, job_title: "Clerk",
  department: "Finance", status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false,
  campaigns_scored: 1, onboarded: true, two_step: true, assignments: [] });
const module = (id, title) => ({ id, key: `key-${id}`, title, kind: "remediation", level: 1, questions: 3,
                                 min_seconds: 60, active: true });
const policy = (id, title) => ({ id, title, version: "1.0", acks: 0, of_users: 2, triggers_remediation: false,
                                 active: true, file_name: null });
const ADMIN_PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 2, modules: 2, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [person("u1", "Ann Lee"), person("u2", "Bo Tran")] },
  "GET /api/portal/admin/modules": { body: [module("m1", "USB safety"), module("m2", "Phishing basics")] },
  "GET /api/portal/admin/policies": { body: [policy("p1", "Acceptable use"), policy("p2", "Clean desk")] },
};
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
// what a screen reader hears after a button's name: the text of the elements its aria-describedby names
const described = (b) => (b.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean)
  .map((id) => { const el = document.getElementById(id); return el ? text(el) : `(no #${id})`; }).join(" ");
const labelled = (label, root = $("view")) => buttonsIn(root).filter((b) => text(b) === label);
async function admin() {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...ADMIN_PAGES });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function tap(label) {
  const b = buttonsIn($("view")).find((x) => text(x) === label);
  b.click();
  await wait(200);
}
// every header cell of the tables drawn: none empty; each row header's first line - the row's name (its cell goes
// on with the address or the key, on a line of their own)
function headers() {
  const heads = [...document.querySelectorAll("#view thead th")].map((th) => text(th));
  const rows = [...document.querySelectorAll("#view tbody tr")].map((tr) => {
    const th = tr.querySelector('th[scope="row"]');
    return th ? text(th.firstElementChild || th) : null;
  });
  return { heads, rows };
}

describe("the administrator's tables", () => {
  test("Employees: each View says whose page it opens; each row is headed by its name; the last column is Actions", async () => {
    await admin();
    await tap("Employees");
    expect(labelled("View").map(described)).toEqual(["Ann Lee", "Bo Tran"]);
    const { heads, rows } = headers();
    expect(heads.at(-1)).toBe("Actions");
    expect(heads.filter((h) => h === "")).toEqual([]);
    expect(rows).toEqual(["Ann Lee", "Bo Tran"]);
  });

  test("Policies: each Retire says which policy it retires", async () => {
    await admin();
    await tap("Policies");
    expect(labelled("Retire").map(described)).toEqual(["Acceptable use", "Clean desk"]);
    const { heads, rows } = headers();
    expect(heads.at(-1)).toBe("Actions");
    expect(rows).toEqual(["Acceptable use", "Clean desk"]);
  });

  test("Modules: each Retire says which module it retires", async () => {
    await admin();
    await tap("Modules");
    expect(labelled("Retire").map(described)).toEqual(["USB safety", "Phishing basics"]);
    const { heads, rows } = headers();
    expect(heads.at(-1)).toBe("Actions");
    expect(rows).toEqual(["USB safety", "Phishing basics"]);
  });
});

describe("the employee's cards", () => {
  const assignment = (id, mod, status) => ({ id, status, reason: "manual", best_score: null, module: mod });
  async function employee(routes) {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 2 }),
                            ...routes });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
  }

  test("My training: each Start and Continue says which lesson it opens", async () => {
    await employee({ "GET /api/portal/assignments": { body: [
      assignment("a1", { key: "k1", title: "USB safety", kind: "remediation", level: 1, description: "" }, "assigned"),
      assignment("a2", { key: "k2", title: "Phishing basics", kind: "awareness", level: 1, description: "" }, "in_progress"),
    ] } });
    expect([...labelled("Start"), ...labelled("Continue")].map(described)).toEqual(["USB safety", "Phishing basics"]);
  });

  test("Policies: each \"I have read and agree\" says which policy it agrees to", async () => {
    await employee({ "GET /api/portal/policies": { body: [
      { id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Be kind.</p>", acknowledged: false },
      { id: "p2", title: "Clean desk", version: "2.0", body_html: "<p>Tidy.</p>", acknowledged: false },
    ] } });
    // the rail's Policies button carries the count of policies waiting ("Policies 2")
    [...$("sideNav").querySelectorAll("button")].find((b) => text(b).startsWith("Policies")).click();
    await wait(200);
    expect(labelled("I have read and agree").map(described)).toEqual(["Acceptable use", "Clean desk"]);
  });
});

describe("the page's own markup and style sheet", () => {
  test("no script writes an empty header cell", () => {
    expect(SOURCE.match(/<th><\/th>/g)).toBeNull();
  });

  test("a row's header cell is drawn as the other cells of its row - not as a column's header", () => {
    const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    const row = plain.match(/(?:^|\})\s*th\[scope="row"\]\{([^}]*)\}/);
    expect(row, 'th[scope="row"]').not.toBeNull();
    expect(row[1]).toMatch(/color:var\(--text\)/);
    expect(row[1]).toMatch(/font-weight:400/);
    expect(row[1]).toMatch(/font-size:\.92rem/);
    expect(row[1]).toMatch(/border-bottom-color:var\(--line-soft\)/);
    expect(plain).toMatch(/tr:hover td,tr:hover th\[scope="row"\]\{background:var\(--card2\)\}/);
  });
});
