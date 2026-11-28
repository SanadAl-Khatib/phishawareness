// FX130 (the final review's FF-1 - FX110's rule completed on the employee's Security page): after an End or a
// Forget that went through - or a 404 that says it ended or went meanwhile - the lists are read again. When that
// re-read failed, the page said the failure alone (7a's RF2 rule): what was done was never said, so an End that
// ended an intruder's sign-in read as one that failed. Now the Security page ends as the Activity review does
// (FX48's way, FX110 - activityFailed(text, lead)): the failure card replaces the lists - no stale list stays -,
// leads with what was done (or the 404's words), and its ONE alert says both; the focus on the page's heading.
import { NETWORK, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const PAGE = "GET /api/portal/security";
const END = "POST /api/portal/security/sessions/s2/end";
const FORGET = "POST /api/portal/security/devices/d1/forget";
const AT = "2026-11-19T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
  sign_ins: [], events: [], wrong_passwords: [],
};
const ENDED = "That sign-in has ended.";
const FORGOTTEN = "That device is forgotten. Its next sign-in counts as a new device.";
const GONE = "No such sign-in or device of yours is still there.";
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
// every text a live region took, from now on (the alert is said ONCE - not the failure, then both)
function heard(id) {
  const box = $(id), took = [];
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return took;
}
// Signed in, on the dashboard; then the Security page; then End, or Forget and its dialog's yes.
async function changeThenRead(label, key, answer, again) {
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

describe("End or Forget, then the lists cannot be read again: the card says both (FX130)", () => {
  const OUTCOMES = [
    ["End went through", "End", END, { body: { status: "ended" } }, ENDED],
    ["Forget went through", "Forget", FORGET, { body: { status: "forgotten" } }, FORGOTTEN],
    ["End: ended meanwhile (404)", "End", END, { status: 404, body: { detail: GONE } }, GONE],
    ["Forget: gone meanwhile (404)", "Forget", FORGET, { status: 404, body: { detail: GONE } }, GONE],
  ];
  const FAILURES = [
    ["a refusal", { status: 503, body: { detail: BUSY } }, BUSY],
    ["no answer", NETWORK, "The portal did not answer."],
    ["an answer of the wrong shape", { body: { ...LISTS, sessions: "none" } },
     "The portal sent an answer this page cannot read."],
  ];
  const CASES = OUTCOMES.flatMap(([done, label, key, answer, said]) => FAILURES.map(([failed, again, why]) =>
    [done, failed, label, key, answer, said, again, why]));
  test.each(CASES)("%s, then %s: the card leads with it, one alert says both, no stale list",
    async (_, __, label, key, answer, said, again, why) => {
      const { alerts, statuses } = await changeThenRead(label, key, answer, again);
      expect(server.sent(key)).toHaveLength(1);
      if (label === "Forget") expect($("forget-dlg").open).toBe(false);
      expect(server.sent(PAGE)).toHaveLength(2);                     // the lists were asked again
      const card = [...$("sec-lists").querySelectorAll("p")].map(text);
      expect(card).toEqual([said, `${FAILED}: ${why}`]);            // was: [failure] - what was done unsaid
      expect($("sec-lists").querySelector("button").textContent.trim()).toBe("Try again");
      expect($("sec-lists").querySelectorAll("section")).toHaveLength(0);   // no list drawn - none stale
      expect(region("oops")).toBe(`${said} ${FAILED}: ${why}`);
      expect(alerts.filter(Boolean)).toEqual([`${said} ${FAILED}: ${why}`]);   // said once, both together
      expect(region("say")).toBe("");
      expect(statuses.filter(Boolean)).toEqual([]);
      expect(document.activeElement).toBe($("sec-title"));          // the page's heading, as before
    });
});

test("the 404's words are the server's: in the card as text - never as markup", async () => {
  const WORDS = '<img id="x" src="x"> <b>gone</b>';
  await changeThenRead("End", END, { status: 404, body: { detail: WORDS } }, { status: 503, body: { detail: BUSY } });
  expect($("sec-lists").querySelector("img, b")).toBeNull();
  expect(text($("sec-lists").querySelector("p"))).toBe(WORDS);
  expect(region("oops")).toBe(`${WORDS} ${FAILED}: ${BUSY}`);
});

describe("as before (FX130 changes nothing else)", () => {
  test("the re-read works after an End: the lists again, what was done said as a status", async () => {
    const { alerts } = await changeThenRead("End", END, { body: { status: "ended" } },
                                            { body: { ...LISTS, unfinished: [] } });
    expect(region("say")).toBe(ENDED);
    expect(alerts.filter(Boolean)).toEqual([]);
    expect($("sec-lists").querySelectorAll("section")).toHaveLength(6);
    expect(document.activeElement).toBe($("sec-title"));
  });

  test("a page that cannot load at first: the failure alone - there is nothing to lead with", async () => {
    server = portalServer({ [EMP_SESSION]: session(), ...employeePages(),
                            [PAGE]: { status: 503, body: { detail: BUSY } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
    expect([...$("sec-lists").querySelectorAll("p")].map(text)).toEqual([`${FAILED}: ${BUSY}`]);
    expect(region("oops")).toBe(`${FAILED}: ${BUSY}`);
  });

  test("Try again after the failure: the lists read again with nothing to lead with", async () => {
    await changeThenRead("End", END, { body: { status: "ended" } }, { status: 503, body: { detail: BUSY } });
    server.on(PAGE, { status: 503, body: { detail: "Still busy." } });
    await tap("Try again", $("sec-lists"));
    expect([...$("sec-lists").querySelectorAll("p")].map(text)).toEqual([`${FAILED}: Still busy.`]);
    expect(region("oops")).toBe(`${FAILED}: Still busy.`);
  });
});
