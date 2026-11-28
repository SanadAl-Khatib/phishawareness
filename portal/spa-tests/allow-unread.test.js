// FX98 + FX99, the portal page's half (the front re-review's Q2 and Q3; the manager's N624 - the console's ALLOW_UNREAD,
// N621): an "Allow until" answered 2xx that this page cannot read - no JSON (a proxy's own page), an empty answer, or
// not the answer's shape (`status: "allowed"`) - may have given the allowance. The page said "Allowed. While it lasts,
// ..." for any 2xx. Now, as after a success, the dialog closes and the lists are read again (the focus on the list's
// heading), and the page says ONCE, as an alert, that it cannot tell whether the allowance was given - the Allowed list
// shows it. Nothing is sent again.
import { NETWORK, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const LIST = { body: { entries: [ANN], time_zone: null } };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-11-27T00:00:00+00:00",
                 granted_by: "boss@acme.test" };
const ALLOWED = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was given. "
  + "Look at the Allowed list to see it.";
const FAILED = "The activity could not be loaded";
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
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// The Activity page, "Allow until" on ann's entry. `raw`: the allow's answer as text, not JSON (a proxy's own page) -
// the request still goes through the fake server, which records it.
async function allowDialog(answer, { raw, review = LIST } = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] }, [REVIEW]: review, [ALLOW]: answer });
  if (raw !== undefined) {
    const table = globalThis.fetch;
    vi.stubGlobal("fetch", async (url, opts = {}) => {
      const res = await table(url, opts);
      return opts.method === "POST" && String(url).endsWith("/e1/allow") ? { ...res, text: async () => raw } : res;
    });
  }
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
  await tap("Allow until");
}
function submitAllow() {
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
// Every live region of the page that holds the sentence now - what a screen reader is given.
const holding = (sentence) => [...document.querySelectorAll('[role="alert"], [role="status"], [aria-live]')]
  .filter((r) => r.textContent.includes(sentence)).map((r) => r.id);

describe("an Allow until answered yes in a way the page cannot read (FX98, FX99 - N624)", () => {
  test.each([
    ["no JSON - a proxy's own page", { body: {} }, "<html><body>Signed in to the proxy</body></html>"],
    ["an empty answer", { body: {} }, ""],
    ["JSON of another shape", { body: { ok: true } }, undefined],
    ["JSON null", { body: null }, undefined],
    ["another status", { body: { status: "done", allowance: LISTED } }, undefined],
  ])("%s: the dialog goes, the lists are read again, and the page says it cannot tell", async (_, answer, raw) => {
    await allowDialog(answer, { raw });
    await submitAllow();
    expect(server.sent(ALLOW)).toHaveLength(1);
    expect($("allow-dlg").open).toBe(false);                         // one more Allow cannot give a second one
    expect(server.sent(REVIEW)).toHaveLength(2);                     // read again, as after a success
    expect(document.activeElement).toBe($("rv-h"));                  // where the focus goes after a success
    expect(region("oops")).toBe(UNREAD);                              // was: "Allowed. ..." in #say
    expect(region("say")).toBe("");
    expect(holding(UNREAD)).toEqual(["oops"]);                        // said once, on the page
    expect(holding("Allowed.")).toEqual([]);
  });

  test("the answer as the server sends it: 'Allowed.' as before, a status", async () => {
    await allowDialog({ body: { status: "allowed", allowance: LISTED } });
    await submitAllow();
    expect($("allow-dlg").open).toBe(false);
    expect(document.activeElement).toBe($("rv-h"));
    expect(region("say")).toBe(ALLOWED);
    expect(region("oops")).toBe("");
  });

  test("then the lists cannot be read again: the card leads with the sentence, said first, then the failure",
    async () => {
      await allowDialog({ body: { ok: true } }, { review: [LIST, NETWORK] });
      await submitAllow();
      const card = [text($("admbody").querySelector("h2")), ...[...$("admbody").querySelectorAll("p")].map(text)];
      expect(card.slice(0, 2)).toEqual([FAILED, UNREAD]);
      expect(region("oops")).toBe(`${UNREAD} ${FAILED}: ${card[2]}`);
      expect(holding(UNREAD)).toEqual(["oops"]);
    });

  test("All countries with your code: the same - the dialog goes with the used code, nothing is sent again",
    async () => {
      await allowDialog({ body: {} }, { raw: "<html>A proxy's own page</html>" });
      const radio = document.querySelector('input[name="allow-scope"][value="any"]');
      radio.click();
      radio.dispatchEvent(new Event("change", { bubbles: true }));
      $("allow-code").value = "123456";
      await submitAllow();
      expect(server.sent(ALLOW).map((r) => r.json().code)).toEqual(["123456"]);
      expect($("allow-dlg").open).toBe(false);
      expect(region("oops")).toBe(UNREAD);
    });
});
