// Phase 8, the code review's C56b-2 (after the small re-review's C-2 - D9's N1954): an older read of the employee's
// dashboard that answers after the NEWEST one was refused is neither kept nor drawn - but it still told its caller "my
// page is drawn there by the newer read", and the newer read had drawn only its card. History's callers took that as
// drawn and drew History from the data kept - older still, from before a policy was acknowledged - over the card
// "Your training could not be loaded": its banner "1 policy(ies) to acknowledge", its alert emptied. Now such an answer
// - taken or refused itself - tells its caller that a newer read's card is shown: nothing is drawn, focused or said
// "Signed in." over it; a change whose read it was ("I have read and agree") still says what it did, as a toast.
// Checked for every page that draws from the data kept (the log, D11's C56b-2): History was the one drawn by a caller
// after the answer.
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait }
  from "./harness.js";

const ME = "GET /api/portal/me";
const POLICIES = "GET /api/portal/policies";
const HISTORY = "GET /api/portal/history";
const ACK = (id) => `POST /api/portal/policies/${id}/ack`;
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const POLICY = (id, acknowledged) => ({ id, title: id === "p1" ? "Acceptable use" : "Clean desk", version: "1.0",
                                        body_html: "<p>Text.</p>", file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
const CARD = "Your training could not be loaded";
const me = (unacked) => ({ body: { ...employeePages()[ME].body, unacked_policies: unacked } });
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const toasts = () => [...$("toasts").querySelectorAll(".toast > span")].map((s) => s.textContent);
const agree = () => buttonsIn($("view")).filter((b) => b.textContent.trim() === "I have read and agree");
async function tap(label) {
  const b = buttonsIn($("view")).find((x) => x.textContent.trim().startsWith(label));
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
function signedIn(routes) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(), [HISTORY]: { body: [] },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  return wait(200);
}

describe("an older read answering after the newest was refused draws nothing over its card (C56b-2)", () => {
  test("History: a policy acknowledged on a page left, History read again (held), History again - refused: the card "
    + "stays when the older read answers - History is not drawn from the data kept", async () => {
    const ack = deferred(), older = deferred();
    await signedIn({ [ME]: [me(1), () => older.promise, BUSY, me(0)],
                     [POLICIES]: [{ body: [POLICY("p1", false)] }, { body: [POLICY("p1", true)] }],
                     [ACK("p1")]: () => ack.promise });
    await tap("Policies");
    agree()[0].click();                                                  // its answer held
    await wait(200);
    await tap("History");                                                // drawn from the data kept
    expect(h1()).toBe("History");
    ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });     // answered on a page left: History read again
    await wait(200);
    await tap("History");                                                // the same page again: read - refused
    await wait(200);
    expect(h1()).toBe(CARD);
    const histories = server.sent(HISTORY).length;
    older.resolve(me(0));                                                // the older read answers last
    await wait(400);
    expect(h1()).toBe(CARD);                                             // was: History, from the data kept
    expect(server.sent(HISTORY)).toHaveLength(histories);
    expect(region("oops")).toContain(BUSY_WORDS);                        // the card's alert stays
    expect(buttonsIn($("view")).some((b) => b.textContent.trim() === "Try again")).toBe(true);
  });

  test("History: the older read refused too, after the newest one's card - the card stays, History is not drawn",
    async () => {
      const ack = deferred(), older = deferred();
      await signedIn({ [ME]: [me(1), () => older.promise, BUSY, me(0)],
                       [POLICIES]: [{ body: [POLICY("p1", false)] }, { body: [POLICY("p1", true)] }],
                       [ACK("p1")]: () => ack.promise });
      await tap("Policies");
      agree()[0].click();
      await wait(200);
      await tap("History");
      ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });   // History read again (held)
      await wait(200);
      await tap("History");                                              // the same page again: read - refused
      await wait(200);
      expect(h1()).toBe(CARD);
      const histories = server.sent(HISTORY).length;
      older.resolve(BUSY);                                               // the older read refused too, last
      await wait(400);
      expect(h1()).toBe(CARD);                                           // was: History, from the data kept
      expect(server.sent(HISTORY)).toHaveLength(histories);
      expect(region("oops")).toContain(BUSY_WORDS);
    });

  test("\"I have read and agree\" whose read is the older one, the newer one refused: its words are still said "
    + "(a toast) - nothing drawn over the card, the focus not moved", async () => {
    const first = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return { body: [POLICY("p1", true), POLICY("p2", false)] }; },
                                  BUSY,
                                  { body: [POLICY("p1", true), POLICY("p2", true)] }],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    agree()[0].click();                                                  // Acceptable use: its read again held
    await wait(200);
    agree()[1].click();                                                  // Clean desk: its read again refused
    await wait(400);
    expect(h1()).toBe(CARD);
    const focus = document.activeElement;
    first.resolve();
    await wait(400);
    expect(h1()).toBe(CARD);
    expect(toasts()).toEqual(["Policy acknowledged."]);                 // Acceptable use's - never dropped
    expect(document.activeElement).toBe(focus);
  });

  test("... and with the focus nowhere when the older read answers: it is not taken to the card - this read drew "
    + "nothing", async () => {
    const first = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return { body: [POLICY("p1", true), POLICY("p2", false)] }; },
                                  BUSY,
                                  { body: [POLICY("p1", true), POLICY("p2", true)] }],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    agree()[0].click();
    await wait(200);
    agree()[1].click();
    await wait(400);
    expect(h1()).toBe(CARD);
    document.activeElement.blur();                                       // a press on nothing: the page body
    first.resolve();
    await wait(400);
    expect(toasts()).toEqual(["Policy acknowledged."]);
    expect(document.activeElement).toBe(document.body);                 // never moved by a read that drew nothing
  });

  test("a pin - History left while its read was on its way, My training drawn by a newer read: History's older read "
    + "answering last draws nothing over My training", async () => {
    const ack = deferred(), older = deferred();
    await signedIn({ [ME]: [me(1), () => older.promise, me(0)],
                     [POLICIES]: [{ body: [POLICY("p1", false)] }, { body: [POLICY("p1", true)] }],
                     [ACK("p1")]: () => ack.promise });
    await tap("Policies");
    agree()[0].click();
    await wait(200);
    await tap("My training");
    ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });     // on a page left: the data kept is old
    await wait(200);
    await tap("History");                                                // read (held)
    await tap("My training");                                            // read - answered, drawn
    expect(h1()).toBe("My training");
    older.resolve(me(0));                                                // History's read answers last
    await wait(400);
    expect(h1()).toBe("My training");
    expect(server.sent(HISTORY)).toHaveLength(0);
  });
});
