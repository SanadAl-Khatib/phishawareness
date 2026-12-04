// The administrators' review of what the sign-in watch noticed about
// employees' accounts (Phase 7a, N20 - the console's "To review" list for the
// portal): on the Activity page, the entries that wait for review - and the
// reviewed ones, with who, when and the note. Marking one reviewed takes an
// optional note. Organisation administrators only (the Activity page's rule).
import { deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait, buttonsIn } from "./harness.js";

const T0 = Date.parse("2026-10-28T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ACTIVITY = "GET /api/portal/admin/activity";
const REVIEW = "GET /api/portal/admin/activity/review";
const MARK = (id) => `POST /api/portal/admin/activity/review/${id}/reviewed`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const AT = "2026-10-28T08:15:00+00:00";
const LATER = "2026-10-28T08:40:00+00:00";
const NOW = "28 October 2026 at 08:15";
const entry = (id, extra = {}) => ({ id, account: "ann@example.test", kind: "copied_device", high: true,
                                     browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1,
                                     reviewed_at: null, reviewed_by: null, note: null, ...extra });
const ANN = entry("e1");
const BOB = entry("e2", { account: "bob@example.test", kind: "heavy_guessing", high: false, browser: null,
                          network: null, count: 23 });
const entries = (...list) => ({ body: { entries: list } });
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const GONE = "No such entry waits for your review.";
const ANN_LINE = `ann@example.test High risk Signed in with a device cookie copied from another browser Firefox, `
  + `network 203.0.113.0/24. ${NOW}.`;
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

const button = (text, root = document.getElementById("view")) => buttonsIn(root)
  .find((b) => b.textContent.trim() === text);
async function tap(text, root) {
  const b = button(text, root);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();
  b.click();
  await wait(200);
}
const items = () => [...document.querySelectorAll("#rv-list li")].map((li) => li.textContent.replace(/\s+/g, " ").trim());
const dlg = () => document.getElementById("review-dlg");
// An organisation administrator on the Activity page.
async function activityPage(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          [ACTIVITY]: { body: [] }, [REVIEW]: entries(ANN, BOB), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
}
function sendNote(text) {
  const note = document.getElementById("review-note");
  note.value = text;
  note.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

test("the overview says where an administrator's own sign-ins are listed", async () => {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  expect(document.getElementById("view").textContent).toContain("Your own sign-ins to these pages - the devices "
    + "and networks your account used - are under Security in the PhishAwareness console. In the console, "
    + "open Account in the side menu (on a phone: Menu, then Account). Security is on that page.");
});

describe("what waits for review", () => {
  test("is on the Activity page, above what happened - each entry with Mark reviewed", async () => {
    await activityPage();
    expect(document.getElementById("rv-h").textContent).toBe("To review");
    expect(items()).toEqual([`${ANN_LINE} Mark reviewed`,
      `bob@example.test Many wrong passwords within an hour (23 times) Unknown browser, unknown network. ${NOW}. `
      + "Mark reviewed"]);
    expect(server.sent(REVIEW)[0].query.get("state")).toBe("open");
    const mark = button("Mark reviewed");
    expect(document.getElementById(mark.getAttribute("aria-describedby")).textContent.replace(/\s+/g, " ").trim())
      .toBe(ANN_LINE);
    expect(button("Waiting for review").getAttribute("aria-pressed")).toBe("true");
    expect(button("Reviewed").getAttribute("aria-pressed")).toBe("false");
  });

  test("nothing waiting says so", async () => {
    await activityPage({ [REVIEW]: entries() });
    expect(document.getElementById("rv").textContent).toContain("Nothing waits for your review.");
    expect(items()).toEqual([]);
  });

  test("the reviewed entries: by whom, when and their note - nothing to press", async () => {
    const done = entry("e9", { reviewed_at: LATER, reviewed_by: "other@acme.test", note: "Asked her - her laptop." });
    await activityPage({ [REVIEW]: (request) => (request.query.get("state") === "reviewed"
      ? entries(done) : entries(ANN)) });
    await tap("Reviewed");
    expect(items()).toEqual([`${ANN_LINE} Reviewed by other@acme.test, 28 October 2026 at 08:40. Note: Asked her - `
      + "her laptop."]);
    expect(button("Reviewed").getAttribute("aria-pressed")).toBe("true");
    expect(button("Mark reviewed")).toBeUndefined();
    expect(server.sent(REVIEW).map((r) => r.query.get("state"))).toEqual(["open", "reviewed"]);
  });

  test("the list already shown, pressed again: nothing is asked again (FX13)", async () => {
    await activityPage();
    const list = document.getElementById("rv-list");
    await tap("Waiting for review");
    expect(server.sent(REVIEW)).toHaveLength(1);
    expect(server.sent(ACTIVITY)).toHaveLength(1);
    expect(document.getElementById("rv-list")).toBe(list);       // not drawn again (its scroll stays)
    expect(document.activeElement).toBe(button("Waiting for review"));
  });

  // Phase 7a, FX17 (review R3): only the pressed button is greyed out, so both
  // lists may be asked at once - the one asked last is the one shown.
  test("the list asked for last is the one shown, whichever answer comes last (FX17)", async () => {
    const held = deferred();
    const done = entry("e9", { reviewed_at: LATER, reviewed_by: "other@acme.test" });
    await activityPage({ [REVIEW]: (request) => (request.query.get("state") === "reviewed"
      ? held.promise.then(() => entries(done)) : entries(ANN)) });
    await tap("Reviewed");
    await tap("Waiting for review");
    expect(items()).toEqual([`${ANN_LINE} Mark reviewed`]);
    held.resolve();
    await wait(200);
    expect(items()).toEqual([`${ANN_LINE} Mark reviewed`]);       // the reviewed answer, late, is dropped
    expect(button("Waiting for review").getAttribute("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(button("Waiting for review"));
  });

  test("... and a late refusal of the list no longer asked for does not hide the one shown (FX17)", async () => {
    const held = deferred();
    await activityPage({ [REVIEW]: (request) => (request.query.get("state") === "reviewed"
      ? held.promise.then(() => ({ status: 503, body: { detail: "The portal is busy - try again in a moment." } }))
      : entries(ANN)) });
    await tap("Reviewed");
    await tap("Waiting for review");
    held.resolve();
    await wait(200);
    expect(items()).toEqual([`${ANN_LINE} Mark reviewed`]);
    expect(region("oops")).toBe("");
  });

  // Phase 7a, FX29 (review SF4): an answer of the wrong shape is "could not be
  // loaded" - not "Nothing waits for your review."
  const UNREADABLE = "The portal sent an answer this page cannot read.";
  test.each([
    ["the review list missing", { [REVIEW]: { body: {} } }],
    ["the review list null", { [REVIEW]: { body: { entries: null } } }],
    ["the review list not a list", { [REVIEW]: { body: { entries: "none" } } }],
    ["the review list an object", { [REVIEW]: { body: { entries: {} } } }],
    ["a page, not data, for the review list", { [REVIEW]: { body: "<html>Sign in to the proxy</html>" } }],
    ["a page, not data, for what happened", { [ACTIVITY]: { body: "<html>Sign in to the proxy</html>" } }],
    ["what happened not a list", { [ACTIVITY]: { body: { rows: [] } } }],
    ["an entry that is not an entry", { [REVIEW]: { body: { entries: [null] } } }],
  ])("an answer with %s: could not be loaded, and Try again shows the next good one (FX29)", async (_, routes) => {
    await activityPage(routes);
    expect(document.querySelector("#admbody h1").textContent).toBe("The activity could not be loaded");
    expect(document.getElementById("admbody").textContent).toContain(UNREADABLE);
    expect(document.getElementById("admbody").textContent).not.toContain("Nothing waits for your review.");
    expect(region("oops")).toBe(UNREADABLE);
    server.on(REVIEW, entries(ANN));
    server.on(ACTIVITY, { body: [] });
    await tap("Try again");
    expect(items()).toEqual([`${ANN_LINE} Mark reviewed`]);
  });

  test("what the server sends is shown as text - never as markup", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    await activityPage({ [REVIEW]: entries(entry("e1", { account: evil, browser: evil, note: evil, reviewed_at: LATER,
                                                         reviewed_by: evil })) });
    expect(document.querySelector("#rv img")).toBeNull();
    expect(items()[0]).toContain(evil);
  });

  test.each([
    ["new_device", "Signed in from a new device"],
    ["new_network", "Signed in from a new network"],
    ["copied_device", "Signed in with a device cookie copied from another browser"],
    ["tries_used_up", "The password was typed, then too many wrong codes"],
    ["code_lock", "Code checks were locked after too many wrong codes"],
    ["different_browser", "A sign-in was used from another browser and was ended"],
    ["network_code_failed", "Wrong codes were typed from a new network - the sign-in was ended"],
    ["wasnt_me", "They said a sign-in wasn't them"],
    ["device_forgotten", "A device was forgotten"],
    ["unfinished", "The password was typed - then the sign-in stopped"],
    ["network_paused", "A sign-in was asked for the code on a new network"],
    ["heavy_guessing", "Many wrong passwords within an hour"],
    ["wasnt_me_mail_failed", "They said a sign-in wasn't them - the link to choose a new password could not be sent"],
    ["a_kind_from_a_later_version", "Something about the account's sign-ins was noticed"],
  ])("the entry %s reads as words", async (kind, words) => {
    await activityPage({ [REVIEW]: entries(entry("k", { kind, high: false })) });
    expect(items()).toEqual([`ann@example.test ${words} Firefox, network 203.0.113.0/24. ${NOW}. Mark reviewed`]);
  });
});

describe("marking an entry reviewed", () => {
  test("a dialog takes an optional note; done: said, the list again, the focus on its heading", async () => {
    await activityPage({ [REVIEW]: [entries(ANN, BOB), entries(BOB)], [MARK("e1")]: { body: { status: "reviewed" } } });
    await tap("Mark reviewed");
    expect(dlg().open).toBe(true);
    expect(document.getElementById("review-h").textContent).toBe("Mark as reviewed?");
    expect(document.getElementById("review-p").textContent)
      .toBe(`Signed in with a device cookie copied from another browser - ann@example.test, ${NOW}.`);
    expect(document.activeElement).toBe(document.getElementById("review-note"));
    expect(document.getElementById("review-note").getAttribute("maxlength")).toBe("500");
    await sendNote("  Asked her - it was her.  ");
    expect(server.sent(MARK("e1"))).toHaveLength(1);
    expect(server.sent(MARK("e1"))[0].json()).toEqual({ note: "Asked her - it was her." });
    expect(server.sent(MARK("e1"))[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(dlg().open).toBe(false);
    expect(region("say")).toBe(MARKED);
    expect(items()).toHaveLength(1);
    expect(document.activeElement).toBe(document.getElementById("rv-h"));
  });

  test("without a note, none is sent", async () => {
    await activityPage({ [MARK("e1")]: { body: { status: "reviewed" } } });
    await tap("Mark reviewed");
    await sendNote("   ");
    expect(server.sent(MARK("e1"))[0].json()).toEqual({});
  });

  test("one reviewed meanwhile: the dialog goes, the list comes again, the sentence is said", async () => {
    await activityPage({ [REVIEW]: [entries(ANN, BOB), entries(BOB)], [MARK("e1")]: { status: 404, body: { detail: GONE } } });
    await tap("Mark reviewed");
    await sendNote("");
    expect(dlg().open).toBe(false);
    expect(region("oops")).toBe(GONE);
    expect(items()).toHaveLength(1);
    expect(document.activeElement).toBe(document.getElementById("rv-h"));
  });

  // RF2: what was done is never said over the failure (it emptied the alert line) - since FX110 the failure
  // card leads with it and its one alert says both (FX48's way; until then the failure alone was said).
  test.each([
    ["marked", { body: { status: "reviewed" } }, MARKED],
    ["reviewed meanwhile", { status: 404, body: { detail: GONE } }, GONE],
  ])("%s, but the lists cannot be read again: the card says what happened, then the failure (RF2, FX110)",
    async (_, answer, said) => {
      await activityPage({ [REVIEW]: [entries(ANN, BOB), { status: 503, body: { detail: "The server is busy." } }],
                           [MARK("e1")]: answer });
      await tap("Mark reviewed");
      await sendNote("");
      await wait(200);
      expect(dlg().open).toBe(false);
      expect(region("oops")).toBe(`${said} The activity could not be loaded: The server is busy.`);   // was: the failure
      expect(region("say")).toBe("");
      const card = document.querySelector("#admbody h1");
      expect(card.textContent).toBe("The activity could not be loaded");
      expect(document.activeElement).toBe(card);
    });

  test("another refusal stays in the dialog, the focus goes to it, and the note stays", async () => {
    await activityPage({ [MARK("e1")]: { status: 503, body: { detail: "The portal is busy - try again in a moment." } } });
    await tap("Mark reviewed");
    await sendNote("It was her.");
    expect(dlg().open).toBe(true);
    expect(region("review-err")).toBe("The portal is busy - try again in a moment.");
    expect(document.activeElement).toBe(document.getElementById("review-err"));
    expect(document.getElementById("review-note").value).toBe("It was her.");
  });

  test("Cancel and Escape close it, and the focus comes back to the entry's button", async () => {
    await activityPage();
    await tap("Mark reviewed");
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Mark reviewed"));
    await tap("Mark reviewed");
    pressEscape();
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Mark reviewed"));
    expect(server.sent(MARK("e1"))).toHaveLength(0);
  });
});

// Escape the browser would not hold (Phase 7a, FX20) - as for "This wasn't me":
// the dialog stays while the entry is being marked; a refusal that finds it
// closed anyway is said in the page.
describe("Mark reviewed: Escape the browser would not hold (FX20)", () => {
  const BUSY = { status: 503, body: { detail: "The portal is busy - try again in a moment." } };
  test("while it is being marked, a second Escape in a row leaves the dialog open", async () => {
    const held = deferred();
    await activityPage({ [MARK("e1")]: () => held.promise });
    await tap("Mark reviewed");
    await sendNote("It was her.");
    pressEscape();
    pressEscape({ held: false });
    expect(dlg().open).toBe(true);
    held.resolve(BUSY);
    await wait(200);
    expect(region("review-err")).toBe("The portal is busy - try again in a moment.");
  });

  test("closed anyway while it is being marked (the focus was outside it): a refusal is said in the page",
    async () => {
      const held = deferred();
      await activityPage({ [MARK("e1")]: () => held.promise });
      await tap("Mark reviewed");
      await sendNote("It was her.");
      document.activeElement.blur();
      pressEscape({ held: false });
      expect(dlg().open).toBe(false);
      held.resolve(BUSY);
      await wait(200);
      expect(region("oops")).toBe("The portal is busy - try again in a moment.");
    });
});

// An Activity answer that comes after the administrator signed out (FX36,
// found by group (e)): it belongs to that sign-in - it lands nowhere, neither
// on the next sign-in's page nor (thrown) on a page that has gone.
describe("an answer after the sign-out (FX36)", () => {
  const ROW = { at: AT, subject_email: "old@example.test", kind: "mfa_reset", by_email: "boss@acme.test" };

  test("the next sign-in's page is not overwritten by the last one's Activity answer", async () => {
    const held = deferred();
    await activityPage({ [ACTIVITY]: [() => held.promise, { body: [] }],
                         "POST /api/portal/admin/auth/logout": { status: 204 } });
    page.App.logout();
    await wait(200);
    page.App.enter("admin");                          // signed in again: the overview
    await wait(200);
    expect(document.querySelector("#admbody h1").textContent).toBe("Overview");
    held.resolve({ body: [ROW] });
    await wait(200);
    expect(document.querySelector("#admbody h1").textContent).toBe("Overview");
    expect(document.getElementById("rv-h")).toBeNull();
    expect(document.getElementById("view").textContent).not.toContain("old@example.test");
  });

  test("... nor does it throw on the signed-out screen", async () => {
    const held = deferred();
    await activityPage({ [ACTIVITY]: [() => held.promise, { body: [] }],
                         "POST /api/portal/admin/auth/logout": { status: 204 } });
    const heard = [];
    const onError = (reason) => { heard.push(String(reason)); };
    process.on("unhandledRejection", onError);
    try {
      page.App.logout();
      await wait(200);
      expect(document.getElementById("admbody")).toBeNull();
      held.resolve({ body: [ROW] });
      await wait(200);
      expect(heard).toEqual([]);
    } finally {
      process.off("unhandledRejection", onError);
    }
  });
});
