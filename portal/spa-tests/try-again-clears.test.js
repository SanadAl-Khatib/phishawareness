// FX87 (agent D's own find in FX41 - N602's rule for the Settings card, on the employee's pages): "Try again" on the
// Security page and on the two-step page takes back what was said of the failed read when pressed - a read that then
// works leaves no stale "Could not load ..." in the page's alert box (it stayed there, red, over the lists that had
// loaded); one that fails again says it again.
import { employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const LISTS = { body: { sessions: [], unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] } };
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
async function press(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function employeePage(tab, path, answers) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(), [path]: answers });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await press(tab);
}

describe("Try again takes back the failure it answers (FX87)", () => {
  test.each([
    ["the Security page", "Security", "GET /api/portal/security", LISTS, "Could not load your sign-ins: "],
    ["the two-step page", "Two-step sign-in", "GET /api/portal/two-step", { body: { recovery_codes_left: 8 } },
     "Could not check your recovery codes: "],
  ])("%s: a read that works then leaves no old failure in the alert box", async (_, tab, path, works, failed) => {
    await employeePage(tab, path, [BUSY, works]);
    expect(region("oops")).toBe(`${failed}${BUSY.body.detail}`);
    await press("Try again");
    expect(server.sent(path)).toHaveLength(2);
    expect(region("oops")).toBe("");                                 // was: the old failure, still there
  });

  test("a read that fails again says it again", async () => {
    await employeePage("Security", "GET /api/portal/security", [BUSY, BUSY]);
    await press("Try again");
    expect(region("oops")).toBe(`Could not load your sign-ins: ${BUSY.body.detail}`);
  });
});
