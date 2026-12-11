// Phase 8, Gate 2's G1, part 2 - the cover and the server's answers (plan_p8_g1.md R4-R6 with its section 7 and the
// security review's changes 3, 6, 7, 10): an end, another account, a sign-out or a link replace the account's pages
// and only then take the cover away; the code to go on alone shows above the cover, and once it is over the sign-in
// is asked at once; no usable answer - none, Block's refusal, a 200 that is not the server's own - keeps the page
// covered and says so, with "Try again"; "Still there?" waits for the page to be shown again; while covered, keys
// reach only the cover and the code to go on.
import { MIN, NETWORK, button, deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal,
         wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const KEEP = "POST /api/portal/auth/session/keepalive";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const BLOCKED = "This network is outside the countries your organisation trusts. An administrator must approve it. "
  + "Your administrators have been told.";
const ASKING = "This page is hidden until the server confirms that you are still signed in.";
const NO_ANSWER = "The server did not answer, so your sign-in could not be checked. This page stays hidden until it is.";
const NOT_ITS_OWN = { body: { detail: "<html><title>Sign in to the network</title></html>" } };   // a proxy's page
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const asked = (key = SESSION) => server.sent(key).length;
let server, page;

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(Date.parse("2026-12-07T09:00:00Z")); });
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function employee(routes = {}, { phone = false } = {}) {
  server = portalServer({ [SESSION]: session(), ...employeePages(), "POST /api/portal/auth/logout": { status: 204 },
                          ...routes });
  page = loadPortal({ phone });
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
const left = () => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
const restored = () => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
function back(answer) {
  server.on(SESSION, answer);
  left();
  restored();
  return wait(200);
}
function changes(el) {
  const seen = [];
  new MutationObserver((list) => seen.push(...list)).observe(el, { childList: true, characterData: true, subtree: true });
  return seen;
}
// what the page holds at the moment the cover goes
function atUncover() {
  const html = document.documentElement, seen = [];
  html.removeAttribute = function removeAttribute(name) {
    if (name === "data-away" && $("view")) seen.push($("view").textContent.replace(/\s+/g, " ").trim());
    return Element.prototype.removeAttribute.call(this, name);
  };
  return seen;
}
afterEach(() => { delete document.documentElement.removeAttribute; });
// the order dialogs were opened in (the top layer's: the last one opened is above the others)
let putBack = null;
afterEach(() => { if (putBack) putBack(); putBack = null; });
function opened() {
  const P = window.HTMLDialogElement.prototype, own = P.showModal, ids = [];
  P.showModal = function showModal() { ids.push(this.id); return own.call(this); };
  putBack = () => { P.showModal = own; };
  return ids;
}
const key = (el, name) => {
  const ev = new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true });
  el.dispatchEvent(ev);
  return ev;
};

describe("R4 - the account's pages replaced: the cover goes once the new screen is in the page", () => {
  test("signed out meanwhile: \"You are signed out\" is drawn, then the cover goes; its heading takes the focus", async () => {
    await employee();
    const seen = atUncover();
    await back(signedOut());
    expect(covered()).toBe(false);
    expect($("away").open).toBe(false);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toContain("You are signed out");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });

  test("another account in this browser: its screen, then no cover", async () => {
    await employee();
    const seen = atUncover();
    await back({ status: 409, body: { detail: "Another account.", code: "other_account" } });
    expect(covered()).toBe(false);
    expect(seen[0]).toContain("Signed in to another account");
  });

  test("the code question's Sign out: the start page, then no cover", async () => {
    await employee();
    await back(PAUSED);
    expect($("confirm-dlg").open).toBe(true);
    const seen = atUncover();
    button("Sign out", $("confirm-dlg")).click();
    await wait(200);
    expect(covered()).toBe(false);
    expect(seen[0]).toContain("How would you like to continue?");
  });

  test("a link pasted into the covered tab: the link's page, then no cover", async () => {
    await employee({ "POST /api/portal/account/link/inspect": { body: { email: "ann@example.test", purpose: "reset" } } });
    const pending = deferred();
    await back(() => pending.promise);
    const seen = atUncover();
    history.replaceState(null, "", "#link=tok-1");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await wait(200);
    expect(covered()).toBe(false);
    expect(seen[0]).toContain("Choose a new password");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });
});

describe("R5 - the code to go on, and only it, shows above the cover", () => {
  test("asked at the return: above the cover, its field focused; the right code asks at once, the 200 uncovers", async () => {
    await employee({ "POST /api/portal/auth/session/confirm": { body: { status: "confirmed" } } });
    const order = opened();
    let n = 0;
    const ok = session();
    await back(() => (++n === 1 ? PAUSED : ok()));
    expect(covered()).toBe(true);
    expect(order).toEqual(["away", "confirm-dlg"]);              // opened after the cover: above it
    expect(document.activeElement).toBe($("cc"));
    const before = asked();
    $("cc").value = "123456";
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(10);                                              // no timer between: asked as the question is over
    expect(asked()).toBeGreaterThan(before);
    expect(covered()).toBe(false);
  });

  test("open when the page was left: raised above the cover at the return, its field focused, nothing said in it",
    async () => {
      const pages = employeePages();
      await employee({ "GET /api/portal/me": [PAUSED, pages["GET /api/portal/me"]] });
      expect($("confirm-dlg").open).toBe(true);
      $("cc").value = "12";                                    // half typed: kept
      const order = opened();
      const said = changes($("confirm-status"));
      await back(() => new Promise(() => {}));
      expect(order).toEqual(["away", "confirm-dlg"]);
      expect($("confirm-dlg").open).toBe(true);
      expect(document.activeElement).toBe($("cc"));
      expect($("cc").value).toBe("12");
      expect(said).toEqual([]);
      expect($("confirm-status").textContent).toBe("");
    });
});

describe("R6 - no usable answer: the cover stays, says so, and offers Try again", () => {
  test("no answer: the second sentence and Try again - said once, not at each question; Try again asks at once",
    async () => {
      await employee();
      await back(NETWORK);
      expect(covered()).toBe(true);
      expect($("away-p").textContent).toBe(NO_ANSWER);
      expect($("awayAgain").classList.contains("hidden")).toBe(false);
      expect(document.activeElement).toBe($("away-h"));
      const said = changes($("away-p"));
      const before = asked();
      await wait(31_000);                                      // the watch asks again by its own schedule
      expect(asked()).toBe(before + 1);
      expect(said).toEqual([]);
      server.on(SESSION, session());
      $("awayAgain").focus();
      $("awayAgain").click();
      expect(asked()).toBe(before + 2);                       // at once
      expect(document.activeElement).toBe($("away-h"));
      expect($("awayAgain").classList.contains("hidden")).toBe(true);
      await wait(200);
      expect(covered()).toBe(false);
    });

  test("Try again with no sign-in left to ask about: the start page, as a fresh load shows it (change 10)", async () => {
    await employee({ "POST /api/portal/account/link/inspect": () => new Promise(() => {}) });
    await back(NETWORK);                                       // covered, no answer: Try again shown
    history.replaceState(null, "", "#link=tok-2");
    window.dispatchEvent(new HashChangeEvent("hashchange"));   // a link pasted: its check never answers
    await wait(10);
    expect(covered()).toBe(true);
    const before = server.requests.length;
    $("awayAgain").click();
    await wait(150);
    expect(server.requests.length).toBe(before);              // nothing left to ask
    expect(covered()).toBe(false);
    expect(document.querySelector("#view h1").textContent).toBe("How would you like to continue?");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });

  test("Block's refusal: the server's own sentence on the cover, with Try again", async () => {
    await employee();
    await back({ status: 401, body: { detail: BLOCKED, code: "outside_country" } });
    expect(covered()).toBe(true);
    expect($("away-p").textContent).toBe(BLOCKED);
    expect($("awayAgain").classList.contains("hidden")).toBe(false);
  });

  test("a 200 that is not the server's own answer (change 3) is none: covered, said so - and no question in a loop",
    async () => {
      await employee();
      await back(NOT_ITS_OWN);
      expect(covered()).toBe(true);
      expect($("away-p").textContent).toBe(NO_ANSWER);
      const before = asked();
      await wait(20_000);
      expect(asked()).toBe(before);
    });
});

describe("change 3 - the portal takes a 200 as the server's own only in its shape, everywhere it asks", () => {
  test("not covered: such an answer is no reason to ask again at once (it asked in a loop)", async () => {
    await employee();
    server.on(SESSION, NOT_ITS_OWN);
    const before = asked();
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
    if (had) Object.defineProperty(document, "visibilityState", had); else delete document.visibilityState;
    await wait(5000);
    expect(asked()).toBe(before + 1);
  });

  test("\"Stay signed in\" answered so: the dialog says the portal did not answer", async () => {
    await employee({ [SESSION]: session({ idleMin: 3 }), [KEEP]: NOT_ITS_OWN });
    await wait(1.5 * MIN);
    expect($("still").open).toBe(true);
    button("Stay signed in", $("still")).click();
    await wait(200);
    expect($("still").open).toBe(true);
    expect($("still-err").textContent).toBe("The portal did not answer. Choose \"Stay signed in\" again.");
  });

  test("the first question of a tab: the card \"Your sign-in could not be checked\"", async () => {
    server = portalServer({ [SESSION]: NOT_ITS_OWN });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    expect(document.querySelector("#view h1").textContent).toBe("Your sign-in could not be checked");
    expect($("who").textContent).toBe("");
  });
});

describe("change 7 - the cover above every dialog; \"Still there?\" waits for the page to be shown", () => {
  test("an administrator's dialog left open: the cover opened after it, the dialog kept; back on the page, the focus "
    + "in it again", async () => {
    server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                            "GET /api/portal/admin/activity": { body: [] },
                            "GET /api/portal/admin/activity/review": { body: { entries: [{
                              id: "e1", account: "ann@example.test", kind: "copied_device", high: true,
                              browser: "Firefox", network: "203.0.113.0/24", at: "2026-12-07T08:15:00+00:00",
                              count: 1, reviewed_at: null, reviewed_by: null, note: null }] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    [...document.querySelectorAll("#sideNav button")].find((b) => b.textContent.trim() === "Activity").click();
    await wait(200);
    button("Mark reviewed", $("view")).click();
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    const note = $("review-note");
    expect(document.activeElement).toBe(note);
    const order = opened();
    const ok = session(ADMIN);
    const pending = deferred();
    server.on(ADM_SESSION, () => pending.promise);
    left();
    restored();
    await wait(10);
    expect(order).toEqual(["away"]);
    expect($("review-dlg").open).toBe(true);
    expect(document.activeElement).toBe($("away-h"));
    pending.resolve(ok());
    await wait(10);
    expect(covered()).toBe(false);
    expect($("review-dlg").open).toBe(true);
    expect(document.activeElement).toBe(note);
  });

  test("\"Still there?\" does not open while covered - it opens once the server's yes has shown the page", async () => {
    const ok = session({ idleMin: 3 });
    await employee({ [SESSION]: ok });
    await wait(50_000);
    await back({ status: 401, body: { detail: BLOCKED, code: "outside_country" } });
    await wait(15_000);                                        // the warning's time passes: it would open now
    expect($("still")?.open ?? false).toBe(false);
    server.on(SESSION, ok);
    $("awayAgain").click();
    await wait(10);
    expect(covered()).toBe(false);
    expect($("still").open).toBe(true);
  });

  test("a \"Stay\" answered under the cover never uncovers - the sign-in is asked again at once", async () => {
    const ok = session({ idleMin: 3 });
    await employee({ [SESSION]: ok });
    await wait(1.5 * MIN);
    expect($("still").open).toBe(true);
    const keep = deferred();
    server.on(KEEP, () => keep.promise);
    button("Stay signed in", $("still")).click();               // pressed just before the page was left
    const waiting = [];
    server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
    left();
    restored();
    await wait(10);
    expect(waiting).toHaveLength(1);
    keep.resolve(ok());
    await wait(10);
    expect(covered()).toBe(true);
    expect(waiting).toHaveLength(2);                           // asked again: the keepalive dropped the return's question
    waiting[1].resolve(ok());
    await wait(10);
    expect(covered()).toBe(false);
  });
});

describe("change 6 - while covered, keys reach only the cover and the code to go on", () => {
  test("a hidden dialog's Escape and Enter do nothing; Tab is not held; no handler of the page hears them", async () => {
    await employee();
    await back(() => new Promise(() => {}));
    const heard = vi.fn();
    document.addEventListener("keydown", heard);
    const h1 = document.querySelector("#view h1");
    expect(key(h1, "Enter").defaultPrevented).toBe(true);
    expect(key(h1, "Escape").defaultPrevented).toBe(true);
    expect(key(document.body, "Tab").defaultPrevented).toBe(false);   // the browser moves the focus into the cover
    expect(heard).not.toHaveBeenCalled();
    key($("away-h"), "a");
    expect(heard).toHaveBeenCalledTimes(1);                    // the cover's own keys go on
    document.removeEventListener("keydown", heard);
  });

  test("F8 reaches no note", async () => {
    await employee();
    page.App.toast("Saved.");
    const at = document.querySelector("#view h1");
    at.focus();
    left();
    key(at, "F8");                                 // a key the hidden page's control would have had
    expect(document.activeElement).toBe($("away-h"));   // on the cover since the pagehide (N2416) - no note took it
    key($("away-h"), "F8");
    expect(document.activeElement).toBe($("away-h"));
  });

  test("a note said while covered keeps the F8 words for one F8 can reach", async () => {
    await employee();
    left();                                        // covered - the page goes on running
    page.App.toast("Saved.");
    await wait(150);
    expect($("toast").textContent).toBe("Saved.");
  });

  test("the phone's open drawer stays open under Escape", async () => {
    await employee({}, { phone: true });
    $("menuBtn").click();
    expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(true);
    const at = document.activeElement;
    left();
    key(at, "Escape");
    expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(true);
  });

  test("the code to go on takes its keys", async () => {
    await employee();
    await back(PAUSED);
    expect(key($("cc"), "1").defaultPrevented).toBe(false);
  });
});
