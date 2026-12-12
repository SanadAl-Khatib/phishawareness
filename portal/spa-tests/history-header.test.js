// Phase 8, the portal plan's item 16 (h) - the user's I1 list, the first draw-order corner (chat 50's N921): History
// reads its own list only, and its header - the banner, the counts, the rail's "Policies, N to acknowledge" - is the
// dashboard's data. A policy acknowledged once its page was left made that data old: every other page reads it again
// when chosen, but History drew the old header - chosen after the answer, or shown when it came. Now History reads the
// dashboard first when it is old, and is read and drawn again when such an answer comes while it is shown.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait, withF8 } from "./harness.js";

const ME = "GET /api/portal/me";
const POLICIES = "GET /api/portal/policies";
const HISTORY = "GET /api/portal/history";
const ACK = "POST /api/portal/policies/p1/ack";
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acknowledged: false, body_html: "", file_name: null };
const ACKED = { ...POLICY, acknowledged: true };
const ROW = { module: "USB safety", score: 0.8, passed: true, attempted_at: "2026-11-28T08:15:00+00:00" };
const SECURITY = { body: { sessions: [], unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] } };
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const rail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim().startsWith(name));
const counted = () => rail("Policies").classList.contains("counted");
const banner = () => $("view").querySelector(".banner").textContent;
async function choose(name) {
  rail(name).focus();
  rail(name).click();
  await wait(200);
}
// the dashboard with one policy to acknowledge; "I have read and agree" pressed - its answer held
async function acknowledging() {
  const before = employeePages({ unacked_policies: 1 })[ME];
  const after = employeePages({ unacked_policies: 0 })[ME];
  const held = deferred();
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(), [ME]: [before, after],
                          [POLICIES]: [{ body: [POLICY] }, { body: [ACKED] }], [HISTORY]: { body: [ROW] },
                          "GET /api/portal/security": SECURITY, [ACK]: () => held.promise });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await choose("Policies");
  expect(counted()).toBe(true);
  [...$("view").querySelectorAll("button")].find((b) => b.textContent === "I have read and agree").click();
  await wait(0);
  return held;
}

test("(i) answered once another page was chosen; then History: its header from the dashboard read again", async () => {
  const held = await acknowledging();
  await choose("Security");
  held.resolve({ body: { status: "ok" } });
  await wait(200);
  expect($("view").querySelector("h1").textContent).toBe("Security");   // the page shown is not History: not drawn
  expect(server.sent(ME)).toHaveLength(1);
  await choose("History");
  expect(server.sent(ME)).toHaveLength(2);                              // read again before History was drawn
  expect([counted(), banner()]).toEqual([false, expect.stringContaining("good standing")]);
  expect($("view").querySelector("h1").textContent).toBe("History");
  expect($("empbody").textContent).toContain("USB safety");             // its own list
});

test("(ii) answered while History is shown: its header drawn again from the dashboard, its list too", async () => {
  const held = await acknowledging();
  await choose("History");
  expect(counted()).toBe(true);                                          // the data read before
  const focus = document.activeElement;
  held.resolve({ body: { status: "ok" } });
  await wait(400);
  expect(server.sent(ME)).toHaveLength(2);
  expect([counted(), banner()]).toEqual([false, expect.stringContaining("good standing")]);
  expect($("view").querySelector("h1").textContent).toBe("History");
  expect($("empbody").textContent).toContain("USB safety");
  expect($("toast").textContent).toBe(withF8("Policy acknowledged."));    // the tab's first toast (A56-2, N1959)
  expect(document.activeElement).not.toBe(document.body);               // never dropped to the page body
  if (focus.isConnected) expect(document.activeElement).toBe(focus);    // where the person had it, when it is still there
});

test("History chosen while the data is current: no read of the dashboard (as before)", async () => {
  const held = await acknowledging();
  held.resolve({ body: { status: "ok" } });                              // answered on its own page: read and drawn there
  await wait(400);
  const reads = server.sent(ME).length;
  await choose("History");
  expect(server.sent(ME)).toHaveLength(reads);
  expect($("empbody").textContent).toContain("USB safety");
});

test("History chosen while the data is old, that read refused: its card says so - Try again draws History, its list too",
  async () => {
    const held = await acknowledging();
    await choose("Security");
    held.resolve({ body: { status: "ok" } });
    await wait(200);
    server.on(ME, [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                   employeePages({ unacked_policies: 0 })[ME]]);
    await choose("History");
    expect($("view").querySelector("h1").textContent).toBe("Your training could not be loaded");
    [...$("view").querySelectorAll("button")].find((b) => b.textContent === "Try again").click();
    await wait(400);
    expect($("view").querySelector("h1").textContent).toBe("History");
    expect($("empbody").textContent).toContain("USB safety");
    expect(counted()).toBe(false);
  });

test("a lesson's answers answered while History is shown: its header drawn again from the dashboard", async () => {
  const held = deferred();
  const before = employeePages({ outstanding_count: 1 })[ME];
  const after = employeePages({ outstanding_count: 0 })[ME];
  server = portalServer({
    "GET /api/portal/auth/session": session(), ...employeePages(), [ME]: [before, after],
    "GET /api/portal/assignments": { body: [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                                              module: { title: "USB safety", kind: "remediation", level: 1,
                                                        description: "A lesson." } }] },
    "GET /api/portal/assignments/a1": { body: { module: { title: "USB safety", kind: "remediation", level: 1,
                                                          min_seconds: 0, video_embed_url: null, resource_url: null,
                                                          lesson_html: "<p>Read.</p>" },
                                                questions: [{ text: "Found a USB stick?", choices: ["Plug it in", "Hand it in"] }],
                                                unlocked: true, watched_seconds: 0 } },
    "POST /api/portal/assignments/a1/exam": () => held.promise, [HISTORY]: { body: [ROW] } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
  document.querySelector('input[name="q0"][value="1"]').checked = true;
  $("exam-submit").click();
  await wait(0);
  await choose("History");
  held.resolve({ body: { passed: true, correct: 1, total: 1, score: 1, pass_threshold: 0.7, attempts_left: 2,
                         restudy_required: false, results: [] } });
  await wait(400);
  expect(server.sent(ME)).toHaveLength(2);
  expect($("view").querySelector("h1").textContent).toBe("History");
  expect([...$("view").querySelectorAll(".stat")].find((x) => x.textContent.includes("Outstanding")).textContent)
    .toContain("0");
});
