// Phase 8, the small re-review's C-2 (code): item 16 (h) had one path left. Two reads of the employee's dashboard on
// their way at once - two policies acknowledged one after the other - and the NEWER one refused: its card "Your
// training could not be loaded" was drawn, but the newest read taken stayed the first page's - so the older read,
// answering after the card, was taken and drawn over it: the second policy unacknowledged again, its "I have read and
// agree" back - the very symptom 16 (h) removed. And its data, kept as current, stayed for every page chosen after.
// Now a refused read that is the newest so far is what an older answer after it is measured by: that answer is
// neither kept nor drawn, nor - refused - said again; the card and its "Try again" stay. And nothing kept passes as
// current once the newest read was refused (a change it was to show - "I have read and agree" - is not in the data
// kept): the next page chosen reads again.
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const POLICIES = "GET /api/portal/policies";
const ACK = (id) => `POST /api/portal/policies/${id}/ack`;
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const POLICY = (id, acknowledged) => ({ id, title: id === "p1" ? "Acceptable use" : "Clean desk", version: "1.0",
                                        body_html: "<p>Text.</p>", file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
const CARD = "Your training could not be loaded";
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const agree = () => buttonsIn($("view")).filter((b) => b.textContent.trim() === "I have read and agree");
async function tap(label) {
  const b = buttonsIn($("view")).find((x) => x.textContent.trim().startsWith(label));
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// every text the alert line takes, in order
function took(id) {
  const said = [], box = $(id);
  new MutationObserver(() => said.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                      subtree: true });
  return () => said.filter(Boolean);
}
function signedIn(routes) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": { body: [] }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  return wait(200);
}

describe("the newest read of the dashboard refused (C56-2)", () => {
  test("two policies acknowledged, the second one's read refused, the first one's answering last: the card stays - "
    + "the older data is neither drawn nor kept", async () => {
    const first = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return { body: [POLICY("p1", true), POLICY("p2", false)] }; },
                                  BUSY,
                                  { body: [POLICY("p1", true), POLICY("p2", true)] }],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    agree()[0].click();                                                 // Acceptable use: its read again held
    await wait(200);
    agree()[1].click();                                                 // Clean desk: its read again refused
    await wait(400);
    expect(h1()).toBe(CARD);
    first.resolve();
    await wait(400);
    expect(h1()).toBe(CARD);                                            // was: Policies, Clean desk's button back
    expect(agree()).toHaveLength(0);
    expect(buttonsIn($("view")).some((b) => b.textContent.trim() === "Try again")).toBe(true);
    // the next page chosen: read again - never drawn from the older data
    await tap("My training");
    await tap("Policies");
    expect(h1()).toBe("Policies");
    expect(agree()).toHaveLength(0);
    expect(server.sent(POLICIES)).toHaveLength(4);
  });

  test("the older read refused too, after the card: no second card, nothing said again", async () => {
    const first = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return BUSY; }, BUSY],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    agree()[0].click();
    await wait(200);
    agree()[1].click();
    await wait(400);
    expect(h1()).toBe(CARD);
    const card = $("view").firstElementChild, alerts = took("oops");
    $("view").querySelector("button").focus();                          // on the card's "Try again"
    first.resolve();
    await wait(400);
    expect($("view").firstElementChild).toBe(card);                     // was: the card drawn again
    expect(alerts()).toEqual([]);                                       // ... and its alert said again
    expect(document.activeElement.textContent.trim()).toBe("Try again");
  });

  test("the newest read refused after its page was left, the older one answering last: not kept - the next Policies "
    + "reads again", async () => {
    const first = deferred(), second = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return { body: [POLICY("p1", true), POLICY("p2", false)] }; },
                                  async () => { await second.promise; return BUSY; },
                                  { body: [POLICY("p1", true), POLICY("p2", true)] }],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    agree()[0].click();
    await wait(200);
    agree()[1].click();
    await wait(200);
    await tap("My training");                                           // the Policies page left, both reads on their way
    second.resolve();
    await wait(400);
    first.resolve();
    await wait(400);
    expect(h1()).toBe("My training");
    await tap("Policies");
    expect(h1()).toBe("Policies");
    expect(agree()).toHaveLength(0);                                    // was: Clean desk's button back, from the older read
    expect(server.sent(POLICIES)).toHaveLength(4);
  });

  test("one policy acknowledged, its read again refused: the next page chosen reads again - its change shown",
    async () => {
      await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false)] }, BUSY, { body: [POLICY("p1", true)] }],
                       [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } } });
      await tap("Policies");
      expect(agree()).toHaveLength(1);
      await tap("I have read and agree");
      expect(h1()).toBe(CARD);
      await tap("Policies");                                            // from the rail
      expect(h1()).toBe("Policies");
      expect(agree()).toHaveLength(0);                                  // was: drawn from the data kept - its button back
      expect(server.sent(POLICIES)).toHaveLength(3);
    });
});
