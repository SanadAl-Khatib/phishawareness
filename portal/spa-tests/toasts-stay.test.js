// Phase 8, the fix round of the re-review: the accessibility review's A-2 with the manager's N1512 - the user's answer
// of 30 Nov ("every message stays until you dismiss it") holds in the portal page too. The page's toast went by a
// clock nothing could hold - 2.6 s, or 8 s - in one box with no button: the sync's counts, a publish's remediation
// count, an emailed link's sentence on a screen left and a missed check's next step stayed nowhere else. Now no toast
// has a clock: each comes on a stack at the window's foot, the newest first, with a Dismiss named with its words; at
// most three - a fourth pushes the oldest out; a Dismiss pressed by keyboard never drops the focus to the page body
// (it goes back where it came from, else to the screen's heading). Its words are said once, by one region for a screen
// reader (the stack itself is no region). The sync's "Syncing..." goes when the sync answers (N1512: it went by its
// clock); the account leaving the tab takes its toasts with its pages (N1751); and while toasts are shown the page
// keeps their height free at its foot, so a control of the page is never left under them (N1752 - the console's
// B4-3 / N1516). jsdom has no layout: the stack's place is given by the test where it is measured.
import process from "node:process";
import { CSS, MIN, deferred, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = "GET /api/portal/admin/overview";
const SYNC = "POST /api/portal/admin/sync";
const OVERVIEW_BODY = { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                pending_escalations: [] } };
const READS = { [OVERVIEW]: OVERVIEW_BODY, "GET /api/portal/admin/employees": { body: [] },
                "GET /api/portal/admin/policies": { body: [] }, "GET /api/portal/admin/modules": { body: [] } };
const synced = (n) => ({ body: { synced: n, changed: 0, not_on_roster: 0, unreachable: 0 } });
const SYNCED = (n) => `Synced ${n} employees, 0 change(s).`;
const BUSY_WORDS = "The server is busy - try again in a moment.";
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
const h1 = () => $("view").querySelector("h1");
// the toasts shown, the newest first: each one's words, and its Dismiss
const stack = () => [...$("toasts").querySelectorAll(".toast")];
const shownWords = () => stack().map((t) => t.querySelector("span").textContent);
const dismissOf = (words) => stack().find((t) => t.querySelector("span").textContent === words)
  .querySelector("button");
const syncButton = () => $("view").querySelector('[data-act="Adm.sync"]');
async function admin(routes = {}, { phone = false } = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...READS, ...routes });
  page = loadPortal({ phone });
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  expect(h1().textContent).toBe("Overview");
}
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
// a press by a pointer: it goes down on the button, then the click comes with a count - a count alone is no pointer's
// (some screen readers' presses carry one - A56c-3, N1969: toast-dismiss-pointer.test.js)
function pointerClick(el) {
  el.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true }));
  el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
}
// every text a region takes, in order
function took(id) {
  const seen = [];
  new MutationObserver(() => seen.push($(id).textContent)).observe($(id), { childList: true, characterData: true,
                                                                           subtree: true });
  return seen;
}

describe("every toast stays until it is dismissed (N1512 - the user's answer of 30 Nov)", () => {
  test("no clock: the sync's result is still shown - and still the region's words - ten minutes on", async () => {
    await admin({ [SYNC]: synced(3) });
    await press(syncButton());
    expect(shownWords()).toEqual([SYNCED(3)]);
    // the tab's first toast: heard with how to reach its Dismiss (A56-2, N1959); shown with its words alone
    expect(region("toast")).toBe(withF8(SYNCED(3)));
    await wait(10 * MIN);
    expect(shownWords()).toEqual([SYNCED(3)]);
    expect(region("toast")).toBe(withF8(SYNCED(3)));
  });

  test("each toast has a Dismiss named with its words; pressed, the toast goes - and its words leave the region",
    async () => {
      await admin({ [SYNC]: synced(3) });
      await press(syncButton());
      const x = dismissOf(SYNCED(3));
      expect([x.tagName, x.type, x.getAttribute("aria-label")]).toEqual(["BUTTON", "button", `Dismiss: ${SYNCED(3)}`]);
      expect(x.textContent).toBe("×");
      expect(x.querySelector("span").getAttribute("aria-hidden")).toBe("true");
      await press(x);
      expect(shownWords()).toEqual([]);
      expect(region("toast")).toBe("");
    });

  test("at most three, the newest first: a fourth pushes the oldest out", async () => {
    await admin({ [SYNC]: [synced(1), synced(2), synced(3), synced(4)] });
    for (let i = 0; i < 4; i += 1) await press(syncButton());
    expect(shownWords()).toEqual([SYNCED(4), SYNCED(3), SYNCED(2)]);
    expect(region("toast")).toBe(SYNCED(4));
  });

  test("the region says the newest toast: an older one's Dismiss leaves it, the newest one's empties it; the same "
    + "words twice are said twice", async () => {
    await admin();
    const said = took("toast");
    page.App.toast("Module created.");
    await wait(200);
    page.App.toast("Module created.");
    await wait(200);
    // emptied, then given the words again (the first with how to reach its Dismiss - A56-2, N1959)
    expect(said).toEqual([withF8("Module created."), "", "Module created."]);
    page.App.toast("Policy retired.");
    await wait(200);
    await press(dismissOf("Module created."));
    expect(region("toast")).toBe("Policy retired.");
    await press(dismissOf("Policy retired."));
    expect(region("toast")).toBe("");
    expect(shownWords()).toEqual(["Module created."]);
  });

  test("a toast's words are the page's text, never its markup", async () => {
    await admin();
    page.App.toast('<img src="x" alt="y"> Saved for <b>ann</b>.');
    await wait(200);
    expect($("toasts").querySelector("img, b")).toBeNull();
    expect(shownWords()).toEqual(['<img src="x" alt="y"> Saved for <b>ann</b>.']);
    expect(dismissOf('<img src="x" alt="y"> Saved for <b>ann</b>.').getAttribute("aria-label"))
      .toBe('Dismiss: <img src="x" alt="y"> Saved for <b>ann</b>.');
  });

  test("the stack is no live region - its buttons are no news; one region says the words, in the page's main part",
    async () => {
      await admin();
      const s = $("toasts");
      expect([s.getAttribute("role"), s.getAttribute("aria-live")]).toEqual([null, null]);
      const r = $("toast");
      expect([r.getAttribute("role"), r.className]).toEqual(["status", "sr-only"]);
      expect(r.closest("main")).not.toBeNull();
      expect(s.closest("main")).not.toBeNull();
      expect(s.contains(r)).toBe(false);
    });
});

describe("where the focus goes when a toast goes - never to the page body", () => {
  test("a Dismiss by keyboard: back where the focus came from, scrolled into view as a focus is", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    const x = dismissOf("Module created.");
    x.focus();
    const back = vi.spyOn(from, "focus");
    x.click();                                                            // Enter or Space: a click with no count
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: false });
  });

  test("from one toast's Dismiss to another's, then pressed: back where it came into the stack from", async () => {
    await admin();
    page.App.toast("Module created.");
    page.App.toast("Policy retired.");
    const from = syncButton();
    from.focus();
    dismissOf("Policy retired.").focus();
    dismissOf("Module created.").focus();
    dismissOf("Module created.").click();
    expect(document.activeElement).toBe(from);
  });

  test("where it came from gone meanwhile - the page drawn again: the screen's heading", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    dismissOf("Module created.").focus();
    from.remove();
    dismissOf("Module created.").click();
    expect(document.activeElement).toBe(h1());
  });

  test("it came from nowhere (the page body): the screen's heading", async () => {
    await admin();
    page.App.toast("Module created.");
    document.activeElement.blur();
    dismissOf("Module created.").focus();
    dismissOf("Module created.").click();
    expect(document.activeElement).toBe(h1());
  });

  // from nowhere: the heading without scrolling - never the page body (F57-2, the console's N1948; it was the body)
  test("a pointer's Dismiss: back where the focus was, the page not moved; from nowhere the heading, the page not "
    + "moved", async () => {
    await admin();
    page.App.toast("Module created.");
    page.App.toast("Policy retired.");
    const from = syncButton();
    from.focus();
    const x = dismissOf("Policy retired.");
    x.focus();                                                            // a mouse's press puts the focus on it
    const back = vi.spyOn(from, "focus");
    pointerClick(x);
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
    document.activeElement.blur();
    const y = dismissOf("Module created.");
    y.focus();
    const head = vi.spyOn(h1(), "focus");
    pointerClick(y);
    expect(shownWords()).toEqual([]);
    expect(document.activeElement).toBe(h1());
    expect(head).toHaveBeenCalledWith({ preventScroll: true });          // the page stays where it is
  });

  test("a toast pushed out by a fourth while its Dismiss has the focus: back where the focus came from", async () => {
    await admin();
    for (const w of ["One.", "Two.", "Three."]) page.App.toast(w);
    const from = syncButton();
    from.focus();
    dismissOf("One.").focus();
    page.App.toast("Four.");
    expect(shownWords()).toEqual(["Four.", "Three.", "Two."]);
    expect(document.activeElement).toBe(from);
  });

  test("the phone's drawer open: the stack is out of reach with the page - the region still heard", async () => {
    await admin({}, { phone: true });
    page.App.toast("Module created.");
    $("menuBtn").click();
    expect($("toasts").closest("[inert]")).not.toBeNull();
    expect($("toast").closest("[inert]")).toBeNull();
    $("drawerClose").click();
    expect($("toasts").closest("[inert]")).toBeNull();
  });
});

describe("the sync's \"Syncing...\" goes when the sync answers (it went by its clock)", () => {
  test("shown while the sync is on its way; it goes - a toast already there stays", async () => {
    const held = deferred();
    await admin({ [SYNC]: () => held.promise });
    page.App.toast("Module created.");
    await press(syncButton());
    expect(shownWords()).toEqual(["Syncing with PhishAwareness...", "Module created."]);
    held.resolve(synced(2));
    await wait(200);
    expect(shownWords()).toEqual([SYNCED(2), "Module created."]);
  });

  test("refused: no toast - the refusal in the alert line", async () => {
    await admin({ [SYNC]: { status: 503, body: { detail: BUSY_WORDS } } });
    await press(syncButton());
    expect(shownWords()).toEqual([]);
    expect(region("oops")).toBe(BUSY_WORDS);
  });

  test("the overview read again after it fails: no toast - its card leads with what the sync did", async () => {
    await admin({ [SYNC]: synced(3) });
    server.on(OVERVIEW, { status: 503, body: { detail: BUSY_WORDS } });
    await press(syncButton());
    expect(h1().textContent).toBe("The overview could not be loaded");
    expect(shownWords()).toEqual([]);                                      // was: "Syncing..." for ever
  });
});

describe("the account leaving the tab takes its toasts (N1751)", () => {
  test("Sign out", async () => {
    await admin({ [SYNC]: synced(3), "POST /api/portal/admin/auth/logout": { status: 204 } });
    await press(syncButton());
    expect(shownWords()).toEqual([SYNCED(3)]);
    await press($("logoutBtn"));
    expect(shownWords()).toEqual([]);
    expect(region("toast")).toBe("");
  });

  test("the sign-in ended: its end screen", async () => {
    await admin({ [SYNC]: [synced(3), signedOut("idle", "Signed out after a while.")],
                  "POST /api/portal/admin/auth/logout": { status: 204 } });
    await press(syncButton());
    await press(syncButton());
    expect(h1().textContent).toBe("You are signed out");
    expect(shownWords()).toEqual([]);
    expect(region("toast")).toBe("");
  });

  test("another account in this browser", async () => {
    await admin({ [SYNC]: [synced(3), { status: 409, body: { detail: "Another account.", code: "other_account" } }] });
    await press(syncButton());
    await press(syncButton());
    expect(h1().textContent).toBe("Signed in to another account");
    expect(shownWords()).toEqual([]);
  });

  test("a link page taking the tab over", async () => {
    await admin({ [SYNC]: synced(3), "POST /api/portal/admin/auth/logout": { status: 204 },
                  "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "bob@example.test" } } });
    await press(syncButton());
    window.location.hash = "#link=tok-123";
    await wait(200);
    expect(h1().textContent).toBe("Choose a new password");
    expect(shownWords()).toEqual([]);
    window.location.hash = "";
  });

  test("what a change did, said once its sign-in had ended, comes after - and stays (C-3)", async () => {
    const held = deferred();
    await admin({ [SYNC]: synced(3), "POST /api/portal/admin/auth/logout": { status: 204 } });
    server.on(OVERVIEW, () => held.promise);
    await press(syncButton());
    held.resolve(signedOut("idle", "Signed out after a while."));
    await wait(200);
    expect(h1().textContent).toBe("You are signed out");
    expect(shownWords()).toEqual([SYNCED(3)]);
    await wait(10 * MIN);
    expect(shownWords()).toEqual([SYNCED(3)]);
  });
});

describe("while toasts are shown the page keeps their height free at its foot (N1752 - the console's N1516)", () => {
  const room = () => document.documentElement.style.getPropertyValue("--toast-room");
  const placed = (top, height) => { $("toasts").getBoundingClientRect = () => ({ top, height, bottom: top + height,
                                                                                 left: 0, right: 0, width: 0 }); };

  test("from the stack's top to the window's foot, and 10 px of air; none shown, none kept", async () => {
    document.documentElement.style.removeProperty("--toast-room");     // a page loaded: none (the sheet's 0px)
    await admin();
    expect(room()).toBe("");
    placed(600, 146);                                    // the window is 768 px tall (jsdom's)
    page.App.toast("Module created.");
    expect(room()).toBe(`${768 - 600 + 10}px`);
    await press(dismissOf("Module created."));
    expect(room()).toBe("0px");
  });

  test("the window resized: measured again", async () => {
    await admin();
    placed(600, 146);
    page.App.toast("Module created.");
    placed(500, 246);
    window.dispatchEvent(new Event("resize"));
    expect(room()).toBe(`${768 - 500 + 10}px`);
  });

  test("the style sheet: the room at the main part's foot, and above each control of the page scrolled into view; "
    + "the stack under the phone's bar, passing the pointer through between its toasts", () => {
    server = portalServer({});
    const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
    // every rule outside a media block that names the selector, its declarations joined
    const rule = (sel) => {
      const hits = [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => m[1].split(",").map((s) => s.trim())
        .includes(sel));
      expect(hits.length, sel).toBeGreaterThan(0);
      return hits.map((m) => m[2]).join(";").replace(/\s/g, "");
    };
    expect(rule("main")).toContain("padding-bottom:var(--toast-room,0px)");
    for (const sel of ["main #view a[href]", "main #view button", "main #view input", "main #view select",
                       "main #view textarea", "main #view iframe", "main #view [tabindex]"]) {
      expect(rule(sel)).toContain("scroll-margin-bottom:var(--toast-room,0px)");
    }
    const s = rule(".toasts");
    expect(s).toContain("position:fixed");
    expect(s).toContain("pointer-events:none");
    expect(Number(s.match(/z-index:(\d+)/)[1])).toBeLessThan(55);
    expect(rule(".toast")).toContain("pointer-events:auto");
  });
});
