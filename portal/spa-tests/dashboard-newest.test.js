// Phase 8, the portal plan's item 16 (h) - the user's I1 list, the second draw-order corner (chat 50's "what still
// stands"): two reads of the employee's dashboard on their way at once - the same page chosen again after another one
// while its data was old, or two policies acknowledged one after the other (each change reads the page again) - kept
// the LAST ANSWER as the page's data, and drew it while its page was still chosen: an older read answering after a
// newer one put older data back (a policy acknowledged shown unacknowledged again, its button back), and its refusal
// drew a failure card over the page the newer read had drawn. Now an older read that answers after a newer one was
// taken is neither kept nor drawn - nor, refused, said.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const POLICIES = "GET /api/portal/policies";
const ACK = (id) => `POST /api/portal/policies/${id}/ack`;
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const POLICY = (id, acknowledged) => ({ id, title: id === "p1" ? "Acceptable use" : "Clean desk", version: "1.0",
                                        body_html: "<p>Text.</p>", file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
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

test("Policies, then History, then Policies - the first read answering last with older data: not kept", async () => {
  const older = deferred(), ack = deferred();
  await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false)] },
                                async () => { await older.promise; return { body: [POLICY("p1", false)] }; },
                                { body: [POLICY("p1", true)] }],
                   [ACK("p1")]: () => ack.promise });
  await tap("Policies");                                                // acknowledged on a page left: the data old
  await tap("I have read and agree");
  await tap("My training");
  ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });
  await wait(400);
  await tap("Policies");                                                // its read: on its way (older)
  await tap("History");
  await tap("Policies");                                                // a newer read: answered, drawn
  expect([h1(), agree().length]).toEqual(["Policies", 0]);
  older.resolve();
  await wait(400);
  await tap("History");
  await tap("Policies");                                                // from the data kept - the newer
  expect([h1(), agree().length]).toEqual(["Policies", 0]);
});

test("two policies acknowledged one after the other, the first one's read answering last: the second stays acknowledged",
  async () => {
    const first = deferred();
    await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                  async () => { await first.promise; return { body: [POLICY("p1", true), POLICY("p2", false)] }; },
                                  { body: [POLICY("p1", true), POLICY("p2", true)] }],
                     [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                     [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
    await tap("Policies");
    const toasts = took("toast");
    agree()[0].click();                                                 // Acceptable use: its read again held
    await wait(200);
    agree()[1].click();                                                 // Clean desk: read again, drawn
    await wait(400);
    expect(agree()).toHaveLength(0);
    first.resolve();
    await wait(400);
    expect(agree()).toHaveLength(0);                                    // was: Clean desk's button back
    expect(h1()).toBe("Policies");
    // the first heard with how to reach its Dismiss (A56-2, N1959)
    expect(toasts()).toEqual([withF8("Policy acknowledged."), "Policy acknowledged."]);
  });

test("... the first one's read refused after the second's was drawn: no failure card over the page", async () => {
  const first = deferred();
  await signedIn({ [POLICIES]: [{ body: [POLICY("p1", false), POLICY("p2", false)] },
                                async () => { await first.promise; return BUSY; },
                                { body: [POLICY("p1", true), POLICY("p2", true)] }],
                   [ACK("p1")]: { body: { acknowledged: true, policy_id: "p1" } },
                   [ACK("p2")]: { body: { acknowledged: true, policy_id: "p2" } } });
  await tap("Policies");
  agree()[0].click();
  await wait(200);
  agree()[1].click();
  await wait(400);
  first.resolve();
  await wait(400);
  expect(h1()).toBe("Policies");                                        // was: "Your training could not be loaded"
  expect($("oops").textContent).toBe("");
});
