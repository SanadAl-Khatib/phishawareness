// FX89 (the front re-review's RF2-5; FX68's twin, N611 - the console's N586): the read asked again when the tab is
// shown (shownAgain - the code was typed in another tab) is a request too. When its answer goes through it counts as
// any request that went through: the #outside line goes, if the probe was sent after the latest refused request;
// a refusal of a request sent before the probe is old news then; a refusal of one sent after it still stands.
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const HISTORY = "GET /api/portal/history";
const ASSIGNMENTS = "GET /api/portal/assignments";
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve "
  + "it. Your administrators have been told.";
const outside = { status: 401, body: { detail: OUTSIDE, code: "outside_country" } };
const SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const paused = { status: 401, body: { detail: SENTENCE, code: "confirm_again" } };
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
// The tab is shown again (the page asks one paused read again - shownAgain).
function shownAgain() {
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
}
// ann signed in; `probe`: the answer to the read asked again when the tab is shown
async function employee(routes, probe) {
  const pages = employeePages();
  server = portalServer({ [EMP_SESSION]: session(), ...pages,
                          [ASSIGNMENTS]: [pages[ASSIGNMENTS], paused, probe], ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

describe("the tab-shown probe that goes through is a request that went through (FX89)", () => {
  test("refused, then a read paused for the code typed in another tab: the probe's 200 takes the line away",
    async () => {
      await employee({ [HISTORY]: outside }, { body: [] });
      await page.App.api("/api/portal/history").catch(() => {});      // sent 1st: refused - the line is said
      await wait(200);
      expect(region("outside")).toBe(OUTSIDE);
      const read = page.App.api("/api/portal/assignments");            // sent 2nd: paused for the code
      await wait(200);
      expect($("confirm-dlg").open).toBe(true);
      shownAgain();                                                     // asked again (3rd): 200
      await wait(200);
      expect(await read).toEqual([]);                                   // the probe's answer is the read's own
      expect($("confirm-dlg").open).toBe(false);
      expect(server.sent(ASSIGNMENTS)).toHaveLength(3);
      expect(region("outside")).toBe("");                               // was: the sentence stayed
    });

  test("a refusal of a request sent before the probe, heard after the probe went through, says nothing",
    async () => {
      const history = deferred();
      await employee({ [HISTORY]: () => history.promise }, { body: [] });
      const old = page.App.api("/api/portal/history").catch(() => {});  // sent 1st: held
      const read = page.App.api("/api/portal/assignments");            // sent 2nd: paused for the code
      await wait(200);
      shownAgain();                                                     // asked again (3rd): 200
      await wait(200);
      expect(await read).toEqual([]);
      history.resolve(outside);                                         // the 1st, refused late: old news
      await old;
      await wait(200);
      expect(region("outside")).toBe("");                               // was: the sentence said
    });

  test("a refusal of a request sent after the probe still stands when the probe's 200 comes", async () => {
    const probe = deferred();
    await employee({ [HISTORY]: outside }, () => probe.promise);
    const read = page.App.api("/api/portal/assignments");              // sent 1st: paused for the code
    await wait(200);
    shownAgain();                                                       // asked again (2nd): held
    await wait(200);
    await page.App.api("/api/portal/history").catch(() => {});        // sent 3rd: refused - the line is said
    await wait(200);
    expect(region("outside")).toBe(OUTSIDE);
    probe.resolve({ body: [] });                                        // the probe (2nd) goes through - older
    await wait(200);
    expect(await read).toEqual([]);
    expect($("confirm-dlg").open).toBe(false);
    expect(region("outside")).toBe(OUTSIDE);                            // the 3rd's refusal stands
  });
});
