// Phase 8, the fix round of the re-review: the code review's C-4 - item 16 (h)-1 reads History and its header again on
// its own when a change answered on a page left finds History shown, "the focus staying where the person has it". When
// that read failed, the card "Your training could not be loaded" took the focus to its heading although the person
// pressed nothing - wherever it was, the rail included. Now the card is drawn and said as before, and the focus moves
// only when the drawing took it (it was inside the page drawn over): back where the person can be.
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const ME = "GET /api/portal/me";
const POLICIES = "GET /api/portal/policies";
const HISTORY = "GET /api/portal/history";
const ACK = "POST /api/portal/policies/p1/ack";
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acknowledged: false, body_html: "", file_name: null };
const ROW = { module: "USB safety", score: 0.8, passed: true, attempted_at: "2026-11-28T08:15:00+00:00" };
const BUSY_WORDS = "The server is busy - try again in a moment.";
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const rail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim().startsWith(name));
async function choose(name) {
  rail(name).focus();
  rail(name).click();
  await wait(200);
}
// a policy acknowledged (its answer held), then History chosen and shown; the dashboard's next read refused
async function historyShownThenRefused() {
  const held = deferred();
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          [ME]: [employeePages({ unacked_policies: 1 })[ME], { status: 503, body: { detail: BUSY_WORDS } }],
                          [POLICIES]: { body: [POLICY] }, [HISTORY]: { body: [ROW] }, [ACK]: () => held.promise,
                          "GET /api/portal/security": { body: { sessions: [], unfinished: [], devices: [], sign_ins: [],
                                                                events: [], wrong_passwords: [] } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await choose("Policies");
  [...$("view").querySelectorAll("button")].find((b) => b.textContent === "I have read and agree").click();
  await wait(0);
  await choose("History");
  expect($("view").querySelector("h1").textContent).toBe("History");
  return held;
}

describe("History read again on its own, that read refused (C-4)", () => {
  test("the focus in the rail: it stays there - the card drawn and said", async () => {
    const held = await historyShownThenRefused();
    const where = rail("My training");
    where.focus();
    held.resolve({ body: { status: "ok" } });
    await wait(400);
    expect($("view").querySelector("h1").textContent).toBe("Your training could not be loaded");
    expect(region("oops")).toContain(BUSY_WORDS);
    expect(document.activeElement).toBe(where);                          // was: the card's heading
  });

  test("the focus inside History, drawn over: where the person can be - the card's heading, never the body",
    async () => {
      const held = await historyShownThenRefused();
      $("view").querySelector("h1").focus();
      held.resolve({ body: { status: "ok" } });
      await wait(400);
      expect(document.activeElement).toBe($("view").querySelector("h1"));
      expect(document.activeElement.textContent).toBe("Your training could not be loaded");
    });

  test("a pin: History chosen with old data and its read refused - the person's own choice: the card's heading",
    async () => {
      const held = await historyShownThenRefused();
      await choose("Security");
      held.resolve({ body: { status: "ok" } });
      await wait(200);
      server.on(ME, { status: 503, body: { detail: BUSY_WORDS } });
      await choose("History");
      expect($("view").querySelector("h1").textContent).toBe("Your training could not be loaded");
      expect(document.activeElement).toBe($("view").querySelector("h1"));
    });
});
