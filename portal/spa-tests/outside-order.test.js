// FX68's twin on the portal page (the console's FX68 is agent C2's): the #outside line follows the NEWEST request that
// has answered. An answer of a request sent before one that has already answered changes nothing: a refusal (Block,
// 401 outside_country) that comes after a later request went through does not say the line again - the network is
// let in now; a success that comes after a later refusal does not take the line away - the network is refused now.
import { MIN, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const HISTORY = "GET /api/portal/history";
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve "
  + "it. Your administrators have been told.";
const outside = { status: 401, body: { detail: OUTSIDE, code: "outside_country" } };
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
// ann's History asked (held); a minute on, the watch's poll - sent later - answers `poll`
async function historyThenAPoll(poll, routes = {}, then = () => {}) {
  const held = deferred();
  server = portalServer({ [EMP_SESSION]: [session()(), session()(), poll, session()()], ...employeePages(),
                          [HISTORY]: () => held.promise, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === "History").click();
  await wait(200);
  then();                                                           // another request, sent after the history's
  await wait(200);
  await wait(MIN);
  expect(server.sent(EMP_SESSION)).toHaveLength(3);                // the poll went after the history's request
  return held;
}

describe("the outside line follows the newest request that answered (FX68's twin)", () => {
  test("a refusal that comes after a later request went through says nothing", async () => {
    const held = await historyThenAPoll(session()());
    expect(region("outside")).toBe("");
    held.resolve(outside);                                          // the earlier request, refused late
    await wait(200);
    expect(region("outside")).toBe("");                             // was: the sentence again
  });

  test("answers in another order: the newest request that went through counts, not the last answer", async () => {
    // History (sent 1st, through late), Security (sent 2nd, refused late), the poll (sent 3rd, through at once)
    const security = deferred();
    const held = await historyThenAPoll(session()(), { "GET /api/portal/security": () => security.promise },
                                        () => [...$("view").querySelectorAll("button")]
                                          .find((b) => b.textContent.trim() === "Security").click());
    held.resolve({ body: [] });                                     // the 1st, through - older than the poll
    await wait(200);
    security.resolve(outside);                                      // the 2nd, refused - older than the poll too
    await wait(200);
    expect(region("outside")).toBe("");
  });

  test("a success that comes after a later refusal does not take the line away", async () => {
    const held = await historyThenAPoll(outside);
    expect(region("outside")).toBe(OUTSIDE);
    held.resolve({ body: [] });                                     // the earlier request, through late
    await wait(200);
    expect(region("outside")).toBe(OUTSIDE);                        // was: taken away
  });
});
