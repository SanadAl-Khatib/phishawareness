// Phase 8, the re-review's Y1 and the manager's N1010: on Policies each policy's sections were shifted to h2 - but its
// own name, which heads its card, was bold text, so a screen reader's list of headings read "Policies, Scope, Who,
// Scope, Purpose" with nothing to say which policy each section belongs to (WCAG 1.3.1, 2.4.6). Now each policy is
// headed by its name, an h2 that looks as the bold name did, and its own content is shifted to start at h3. A lesson
// is unchanged (its h1 is the lesson's title; lesson-headings.test.js).
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";
import { cascade } from "./cascade.js";

const POLICIES = [
  { id: "p1", title: "Acceptable use", version: "1.0", body_html: "<h3>Scope</h3><p>All staff.</p><h4>Who</h4>",
    file_name: null, acknowledged: false, acknowledged_at: null },
  { id: "p2", title: "Clean desk", version: "2.1", body_html: "<h2>Purpose</h2><p>Lock it.</p>", file_name: null,
    acknowledged: true, acknowledged_at: "2026-11-28T09:00:05+00:00" },
];
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const outline = () => [...$("view").querySelectorAll("h1,h2,h3,h4,h5,h6")]
  .map((h) => [Number(h.tagName[1]), h.textContent.trim()]);
async function policies() {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                          "GET /api/portal/policies": { body: POLICIES } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("sideNav").querySelector(`[data-args='["policies"]']`).click();
  await wait(200);
}

describe("each policy is headed by its name (Y1)", () => {
  test("its name an h2 under the page's h1, its sections from h3 - none skipped", async () => {
    await policies();
    expect(outline()).toEqual([[1, "Policies"], [2, "Acceptable use"], [3, "Scope"], [4, "Who"],
                               [2, "Clean desk"], [3, "Purpose"]]);
  });

  test("the name's heading is what \"I have read and agree\" names, its version beside it, not in it", async () => {
    await policies();
    const name = $("epol-p1");
    expect(name.tagName).toBe("H2");
    const agree = [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === "I have read and agree");
    expect(agree.getAttribute("aria-describedby")).toBe("epol-p1");
    expect(name.parentElement.querySelector(".pill").textContent).toBe("v1.0");
    expect(name.contains(name.parentElement.querySelector(".pill"))).toBe(false);
  });

  test("it looks as the bold name did: in the line, the text's own face and size, bold, no margin", async () => {
    await policies();
    const name = $("epol-p1");
    expect(cascade(name, "display")).toBe("inline");
    expect(cascade(name, "margin")).toBe("0");
    expect(cascade(name, "font-family")).toBe("inherit");
    expect(cascade(name, "font-size")).toBe("inherit");
    expect(cascade(name, "font-weight")).toBe("700");
    expect(cascade(name, "letter-spacing")).toBe("normal");
  });
});
