// The reviewer's R2-F5 and R2-F6 (points 2b and 10b, chat 50's third round). (a) The employee's page counter moved at
// EVERY render(), so the same page drawn again counted as a page left: the Policies tab pressed again while "I have
// read and agree" was on its way - its yes was said but not drawn (the page still offered the button), its refusal was
// named as for a page left ("Not acknowledged: ..."); two acknowledgements on one page - the first one's own re-read
// moved the counter, and the second's refusal was named although the page was never left. Now the counter moves only
// when ANOTHER page is chosen (a tab, a lesson, History, "Back to my training"): the same page pressed again, or drawn
// again by a change's own re-read, moves nothing (the administrator's `again`). (b) With the dashboard's data old (a
// change answered on a page left), a tab chosen reads the dashboard first, and that draw was not guarded: Policies
// pressed (its reads on their way), History pressed and drawn, the reads landed - Policies was drawn over History. Now
// the choice is taken where it is made, and the dashboard's page is drawn only while it still holds: the later choice
// wins.
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const ACK = (id) => `POST /api/portal/policies/${id}/ack`;
const HISTORY = "GET /api/portal/history";
const SECURITY = "GET /api/portal/security";
const END = "POST /api/portal/security/sessions/s2/end";
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const POLICY = (id, title, acknowledged) => ({ id, title, version: "1.0", body_html: "<p>Text.</p>", file_name: null,
                                              acknowledged,
                                              acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
const AT = "2026-11-28T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [], sign_ins: [], events: [], wrong_passwords: [],
};
const ROW = { module: "USB safety", score: 1, passed: true, attempted_at: AT };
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
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const current = () => {
  const on = document.querySelector("#sideNav [aria-current=page]");
  return on ? on.textContent.trim() : null;
};
const buttons = (label) => buttonsIn($("view")).filter((x) => x.textContent.trim() === label);
async function tap(label) {
  const b = buttons(label)[0];
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// every text the toast - or the alert line - takes from now on (since item 5 a refusal stays in the alert line)
function taken(id) {
  const took = [], box = $(id);
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return () => took.filter(Boolean);
}
const toasts = () => taken("toast"), alerts = () => taken("oops");
const reads = () => [ME, ASSIGNMENTS, POLICIES].map((k) => server.sent(k).length);
async function employee(routes = {}, policies = [POLICY("p1", "Acceptable use", false)]) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [ASSIGNMENTS]: { body: [] },
                          [POLICIES]: { body: policies }, [HISTORY]: { body: [] }, [SECURITY]: { body: LISTS },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(current()).toBe("My training");
}

describe("(a) the same page pressed again, or drawn again by a change's own re-read, is not a page left", () => {
  test("Policies pressed again while \"I have read and agree\" is on its way: its yes read and drawn there", async () => {
    const held = deferred();
    await employee({ [ACK("p1")]: () => held.promise });
    await tap("Policies");
    await tap("I have read and agree");
    await tap("Policies");                                            // the same page, chosen again
    const before = reads(), said = toasts();
    server.on(POLICIES, { body: [POLICY("p1", "Acceptable use", true)] });
    held.resolve({ body: { acknowledged: true, policy_id: "p1" } });
    await wait(400);
    expect(said()).toEqual([withF8("Policy acknowledged.")]);        // the tab's first toast (A56-2, N1959)
    expect(reads()).toEqual(before.map((n) => n + 1));                // read again ...
    expect(current()).toBe("Policies");
    expect(buttons("I have read and agree")).toHaveLength(0);         // ... and drawn: acknowledged
    expect(text($("empbody"))).toContain("Acknowledged");
  });

  test("... refused: said as on its own page - its own sentence", async () => {
    const held = deferred();
    await employee({ [ACK("p1")]: () => held.promise });
    await tap("Policies");
    await tap("I have read and agree");
    await tap("Policies");
    const said = alerts();
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([BUSY_WORDS]);
    expect(current()).toBe("Policies");
  });

  test("two acknowledgements on one page: the first one's re-read moves nothing - the second's refusal is its own "
    + "page's, its yes is drawn", async () => {
    const first = deferred(), second = deferred(), third = deferred();
    await employee({ [ACK("p1")]: () => first.promise, [ACK("p2")]: [() => second.promise, () => third.promise] },
                   [POLICY("p1", "Acceptable use", false), POLICY("p2", "Clean desk", false)]);
    await tap("Policies");
    const [one, two] = buttons("I have read and agree");
    one.click(); two.click();                                         // both pressed on the Policies page
    await wait(200);
    server.on(POLICIES, { body: [POLICY("p1", "Acceptable use", true), POLICY("p2", "Clean desk", false)] });
    first.resolve({ body: { acknowledged: true, policy_id: "p1" } }); // its yes: Policies read and drawn again
    await wait(400);
    expect(current()).toBe("Policies");
    let said = alerts();
    second.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([BUSY_WORDS]);                             // its own page's refusal
    await wait(3_000);
    await tap("I have read and agree");                               // p2 again: its yes
    said = toasts();
    const before = reads();
    server.on(POLICIES, { body: [POLICY("p1", "Acceptable use", true), POLICY("p2", "Clean desk", true)] });
    third.resolve({ body: { acknowledged: true, policy_id: "p2" } });
    await wait(400);
    expect(said()).toEqual(["Policy acknowledged."]);
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(buttons("I have read and agree")).toHaveLength(0);
  });

  test("Security pressed again while End is on its way: its answer read and said on its own page", async () => {
    const held = deferred();
    await employee({ [END]: () => held.promise });
    await tap("Security");
    await tap("End");
    await tap("Security");                                            // the same page, chosen again
    const lists = server.sent(SECURITY).length;
    held.resolve({ body: { status: "ended" } });
    await wait(400);
    expect(server.sent(SECURITY)).toHaveLength(lists + 1);            // the lists read again
    expect(region("say")).toBe("That sign-in has ended.");
    expect(current()).toBe("Security");
  });

  test("another page chosen (as before): the refusal named as for a page left", async () => {
    const held = deferred();
    await employee({ [ACK("p1")]: () => held.promise });
    await tap("Policies");
    await tap("I have read and agree");
    await tap("My training");
    const said = alerts();
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([`Not acknowledged: ${BUSY_WORDS}`]);
    expect(current()).toBe("My training");
  });

  test("History pressed again while its list is on its way: only the newest list is drawn", async () => {
    const first = deferred(), second = deferred();
    await employee({ [HISTORY]: [() => first.promise, () => second.promise] });
    await tap("History");
    await tap("History");
    second.resolve({ body: [ROW] });
    await wait(400);
    first.resolve({ body: [] });                                      // the older answer, last
    await wait(400);
    expect(current()).toBe("History");
    expect(text($("empbody"))).toContain("USB safety");
  });

  test("... the older read refused: not said - the newer one is the page's", async () => {
    const first = deferred(), second = deferred();
    await employee({ [HISTORY]: [() => first.promise, () => second.promise] });
    await tap("History");
    await tap("History");
    const said = toasts();
    second.resolve({ body: [ROW] });
    first.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([]);
    expect(text($("empbody"))).toContain("USB safety");
  });
});

// a change answered on a page left: the dashboard's data is old - the next page chosen reads it first
async function dataOld() {
  const ack = deferred();
  await employee({ [ACK("p1")]: () => ack.promise });
  await tap("Policies");
  await tap("I have read and agree");
  await tap("My training");
  ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });
  await wait(400);
  expect(current()).toBe("My training");
}

describe("(b) a choice whose dashboard read is on its way draws only while no later page was chosen", () => {
  test("Policies (its read on its way), then History: History stays - nothing drawn over it", async () => {
    await dataOld();
    const held = deferred();
    // History reads the dashboard first too while the data is old (item 16 (h)): its own read answers at once
    server.on(POLICIES, [async () => { await held.promise; return { body: [POLICY("p1", "Acceptable use", true)] }; },
                         { body: [POLICY("p1", "Acceptable use", true)] }]);
    await tap("Policies");
    expect(current()).toBe("My training");                            // read first
    await tap("History");
    expect(current()).toBe("History");
    held.resolve();
    await wait(400);
    expect(current()).toBe("History");
    expect(text($("empbody"))).toContain("No attempts yet.");
    const before = reads();
    await tap("Policies");                                            // the data the late read brought: no read now
    expect(reads()).toEqual(before);
    expect(current()).toBe("Policies");
    expect(buttons("I have read and agree")).toHaveLength(0);
  });

  test("Policies, then Security, both reading - the earlier answering last: Security stays", async () => {
    await dataOld();
    const first = deferred(), second = deferred();
    const answer = (gate) => async () => { await gate.promise; return { body: [POLICY("p1", "Acceptable use", true)] }; };
    server.on(POLICIES, [answer(first), answer(second)]);
    await tap("Policies");
    await tap("Security");
    second.resolve();
    await wait(400);
    expect(current()).toBe("Security");
    first.resolve();
    await wait(400);
    expect(current()).toBe("Security");
  });

  test("its read refused once History was chosen: no error card over History", async () => {
    await dataOld();
    const held = deferred();
    // History reads the dashboard first too while the data is old (item 16 (h)): its own read answers at once
    server.on(POLICIES, [async () => { await held.promise; return BUSY; }, { body: [POLICY("p1", "Acceptable use", true)] }]);
    await tap("Policies");
    await tap("History");
    held.resolve();
    await wait(400);
    expect(current()).toBe("History");
    expect($("view").querySelector("h1").textContent).toBe("History");
  });

  test("the earlier choice's late answer moves no focus", async () => {
    await dataOld();
    const held = deferred();
    server.on(POLICIES, async () => { await held.promise; return { body: [POLICY("p1", "Acceptable use", true)] }; });
    await tap("Policies");
    await tap("History");
    const elsewhere = document.getElementById("logoutBtn");
    elsewhere.focus();
    held.resolve();
    await wait(400);
    expect(document.activeElement).toBe(elsewhere);
  });
});
