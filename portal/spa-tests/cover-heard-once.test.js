// Phase 8 chat 59, second fix round - N2417 (the eighth look's B8-LN-3 and its portal twin): each sentence of the cover
// is heard ONCE - at a return, at the change to "no answer" and at "Try again" a screen reader is sent the heading once
// and each sentence once. In the look NVDA was sent "Checking your sign-in" four times in 8 ms at a return: the dialog's
// name (its aria-labelledby was the heading), the focused heading, the heading's words written again (a name change of
// the focused element), and NVDA's own say-all. Now: the dialog is named by the product's line above the heading; the
// heading's and the button's words are written only when they change; the heading is not focused again while it has
// the focus; each sentence goes into the cover's live line once (emptied, then set).
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const ASKING = "This page is hidden until the server confirms that you are still signed in.";
const NO_ANSWER = "The server did not answer, so your sign-in could not be checked. This page stays hidden until it is.";
const $ = (id) => document.getElementById(id);
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

// every text put into `el`, one entry each - two set in the same task too
function texts(el) {
  const seen = [];
  new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "characterData") seen.push(r.target.textContent);
      for (const n of r.addedNodes) seen.push(n.textContent);
    }
  }).observe(el, { childList: true, characterData: true, subtree: true });
  return seen;
}
async function employee() {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
const headingFocused = (spy) => spy.mock.contexts.filter((el) => el === $("away-h")).length;

test("the cover is named by the product's line, not by its heading: the dialog and its focused heading do not both "
  + "say the heading's words", async () => {
  await employee();
  const name = $($("away").getAttribute("aria-labelledby"));
  expect(name).not.toBeNull();
  expect(name.textContent).toBe(page.App.PRODUCT);
  expect($("away").contains(name)).toBe(true);
  expect(name.textContent).not.toBe($("away-h").textContent);
});

test("at a return: the heading focused once (at the pagehide), its words and the button's not written again, the "
  + "sentence put in once", async () => {
  await employee();
  document.querySelector("#sideNav button:not([aria-current])").focus();
  const waiting = [];
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  const focus = vi.spyOn(HTMLElement.prototype, "focus");
  const h = texts($("away-h")), b = texts($("awayAgain")), p = texts($("away-p"));
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(150);
  expect(document.activeElement).toBe($("away-h"));
  expect(headingFocused(focus)).toBe(1);
  expect(h).toEqual([]);
  expect(b).toEqual([]);
  expect(p.filter(Boolean)).toEqual([ASKING]);
});

test("at 'no answer': the sentence once, the heading's words untouched, no new focus; at 'Try again': the heading takes "
  + "the focus once, the checking sentence once, then the no-answer sentence once", async () => {
  await employee();
  server.on(SESSION, { status: 503, body: { detail: "Busy." } });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  const focus = vi.spyOn(HTMLElement.prototype, "focus");
  const h = texts($("away-h")), b = texts($("awayAgain")), p = texts($("away-p"));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(300);
  expect($("away-p").textContent).toBe(NO_ANSWER);
  expect(p.filter(Boolean)).toEqual([NO_ANSWER]);               // the checking one was cut by the answer within 100 ms
  expect(headingFocused(focus)).toBe(0);                        // focused since the pagehide
  $("awayAgain").focus();
  focus.mockClear();
  p.length = 0;
  $("awayAgain").click();
  await wait(300);
  expect(headingFocused(focus)).toBe(1);
  expect(document.activeElement).toBe($("away-h"));
  expect(p.filter(Boolean)).toEqual([NO_ANSWER]);
  expect(h).toEqual([]);
  expect(b).toEqual([]);
});

test("a page left for good: at its return its sentence once, its heading's words (set at the pagehide) not written "
  + "again", async () => {
  server = portalServer({ "POST /api/portal/account/link/inspect": { body: { email: "ann@example.test",
                                                                             purpose: "reset" } } });
  page = loadPortal();
  history.replaceState(null, "", "#link=tok-1");
  page.App.boot();
  await wait(200);
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  expect($("away-h").textContent).toBe("This page was left");
  const h = texts($("away-h")), b = texts($("awayAgain")), p = texts($("away-p"));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect(h).toEqual([]);
  expect(b).toEqual([]);
  expect(p.filter(Boolean)).toEqual(["It is not shown again after you have left it. To go on, open the link in your "
    + "e-mail again."]);
});
