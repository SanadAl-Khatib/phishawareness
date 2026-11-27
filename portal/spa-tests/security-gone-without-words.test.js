// F1 point 3 (Phase 7b's Gate 2; the manager's N651 - FX103's model): on the employee's Security page an End or a
// Forget answered 404 ("not found": it ended, or went, meanwhile) with NO words - its detail empty, only spaces, or an
// empty list - said nothing at all: the lists came again, and nothing told why the row went. The portal's own server
// always sends words for these 404s ("No such sign-in or device of yours is still there."); a proxy or another server
// may not. Now such a 404 says the page's own sentence of what is there now - never what was done (it did not happen
// here): End - "That sign-in is no longer waiting for a code."; Forget - "That device is no longer on your list." A
// 404 with words: its words, as before; one with no detail at all: api()'s "HTTP 404", as everywhere on the page.
import { employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const PAGE = "GET /api/portal/security";
const END = "POST /api/portal/security/sessions/s2/end";
const FORGET = "POST /api/portal/security/devices/d1/forget";
const AT = "2026-11-27T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
  sign_ins: [], events: [], wrong_passwords: [],
};
const AGAIN = { body: { ...LISTS, unfinished: [], devices: [] } };       // the row has gone
const ENDED = "That sign-in has ended.";
const FORGOTTEN = "That device is forgotten. Its next sign-in counts as a new device.";
const END_GONE = "That sign-in is no longer waiting for a code.";
const FORGET_GONE = "That device is no longer on your list.";
const GONE = "No such sign-in or device of yours is still there.";       // the portal's own 404 words
const FAILED = "Could not load your sign-ins";
const BUSY = "The server is busy - try again in a moment.";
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
// every text a live region took, from now on
function heard(id) {
  const box = $(id), took = [];
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return took;
}
// Signed in, on the dashboard; then the Security page; then End, or Forget and its dialog's yes.
async function act(label, key, answer, again = AGAIN) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [PAGE]: [{ body: LISTS }, again],
                          [key]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Security");
  const alerts = heard("oops"), statuses = heard("say");
  await tap(label);
  if (label === "Forget") await tap("Yes, forget it", $("forget-dlg"));
  await wait(200);
  return { alerts, statuses };
}
const ACTIONS = [["End", END, END_GONE, ENDED], ["Forget", FORGET, FORGET_GONE, FORGOTTEN]];
const NO_WORDS = [["empty", ""], ["only spaces", "   "], ["an empty list", []]];
const CASES = ACTIONS.flatMap(([label, key, own, done]) => NO_WORDS.map(([what, detail]) =>
  [label, what, key, own, done, detail]));

describe("End or Forget answered 404 with no words: the page's own sentence of what is there now", () => {
  test.each(CASES)("%s, its detail %s: said once as an alert - never what was done",
    async (label, _, key, own, done, detail) => {
      const { alerts, statuses } = await act(label, key, { status: 404, body: { detail } });
      expect(server.sent(key)).toHaveLength(1);
      if (label === "Forget") expect($("forget-dlg").open).toBe(false);
      expect(server.sent(PAGE)).toHaveLength(2);                     // the lists again, as before
      expect($("sec-lists").querySelectorAll("section")).toHaveLength(6);
      expect(region("oops")).toBe(own);
      expect(alerts.filter(Boolean)).toEqual([own]);
      expect(region("say")).toBe("");
      expect(statuses.filter(Boolean)).toEqual([]);
      expect(document.body.textContent).not.toContain(done);         // it did not happen here
      expect(document.activeElement).toBe($("sec-title"));          // the page's heading, as before
    });

  test.each(ACTIONS)("%s: and when the lists cannot be read again - the card leads with it, one alert says both",
    async (label, key, own) => {
      const { alerts } = await act(label, key, { status: 404, body: { detail: "" } },
                                   { status: 503, body: { detail: BUSY } });
      expect([...$("sec-lists").querySelectorAll("p")].map(text)).toEqual([own, `${FAILED}: ${BUSY}`]);
      expect(region("oops")).toBe(`${own} ${FAILED}: ${BUSY}`);
      expect(alerts.filter(Boolean)).toEqual([`${own} ${FAILED}: ${BUSY}`]);
      expect(document.activeElement).toBe($("sec-title"));
    });
});

describe("as before", () => {
  test.each(ACTIONS)("%s answered 404 with words: its words", async (label, key) => {
    await act(label, key, { status: 404, body: { detail: GONE } });
    expect(region("oops")).toBe(GONE);
  });

  test.each(ACTIONS)("%s answered 404 with no detail at all: \"HTTP 404\", as everywhere on the page",
    async (label, key) => {
      await act(label, key, { status: 404, body: {} });
      expect(region("oops")).toBe("HTTP 404");
    });

  test.each(ACTIONS)("%s that went through: what was done, as a status", async (label, key, _, done) => {
    await act(label, key, { body: { status: label === "End" ? "ended" : "forgotten" } });
    expect(region("say")).toBe(done);
    expect(region("oops")).toBe("");
  });

  test.each(ACTIONS)("%s refused with no words (503): as before - the 404's sentence is not made up for it",
    async (label, key) => {
      await act(label, key, { status: 503, body: { detail: "" } });
      expect(server.sent(PAGE)).toHaveLength(1);                     // no read again for a refusal
      expect(region("oops")).toBe("");
      expect(document.body.textContent).not.toContain(label === "End" ? END_GONE : FORGET_GONE);
    });

  test.each(ACTIONS)("%s refused with words (503): its words, as before (Forget's in its dialog)",
    async (label, key) => {
      await act(label, key, { status: 503, body: { detail: BUSY } });
      if (label === "Forget") {
        expect($("forget-dlg").open).toBe(true);
        expect($("forget-err").textContent).toBe(BUSY);
      } else {
        expect(region("oops")).toBe(BUSY);
      }
    });
});
