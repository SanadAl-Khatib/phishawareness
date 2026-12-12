// Phase 8 chat 59, N2403 (the manager's call for both apps; chat 58's open point 8): no request of the page has a time
// limit of its own, so a session question that hangs - no answer, no error - left the cover on "Checking your sign-in"
// with no button until the browser gave the request up. Now a covered page's question with no answer for 10 seconds
// makes the cover say what it says for no answer - the same sentence, with "Try again" - and nothing else changes: the
// question stays on its way and its 200 still shows the page; "Try again" asks a new one. The timer only says.
import { NETWORK, deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const ASKING = "This page is hidden until the server confirms that you are still signed in.";
const NO_ANSWER = "The server did not answer, so your sign-in could not be checked. This page stays hidden until it is.";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const shown = (el) => !el.classList.contains("hidden");
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

// an employee's page back from the cache, its session questions held until the test answers them
async function back() {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const waiting = [], ok = session();
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(150);
  expect(waiting).toHaveLength(1);
  return { waiting, ok };
}

test("no answer for 10 seconds: the cover says the server did not answer, with Try again - the question stays on its "
  + "way, nothing more is asked, and its 200, coming later, shows the page", async () => {
  const { waiting, ok } = await back();
  await wait(9_700);
  expect($("away-p").textContent).toBe(ASKING);
  expect(shown($("awayAgain"))).toBe(false);
  await wait(400);
  expect($("away-p").textContent).toBe(NO_ANSWER);
  expect(shown($("awayAgain"))).toBe(true);
  expect($("awayAgain").textContent).toBe("Try again");
  expect(covered()).toBe(true);
  await wait(20_000);
  expect(waiting).toHaveLength(1);                             // the timer only says
  waiting[0].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

test("Try again asks a new one, with 10 seconds of its own - the first question's late answer neither shows the page "
  + "nor stops the second's timer", async () => {
  const { waiting, ok } = await back();
  await wait(10_100);
  $("awayAgain").click();
  await wait(150);
  expect(waiting).toHaveLength(2);
  expect($("away-p").textContent).toBe(ASKING);
  expect(shown($("awayAgain"))).toBe(false);
  waiting[0].resolve(ok());                                     // the first: an older question now
  await wait(10);
  expect(covered()).toBe(true);
  await wait(10_000);
  expect($("away-p").textContent).toBe(NO_ANSWER);              // the second's 10 seconds
  waiting[1].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

test("answered within 10 seconds: nothing said, the page shown", async () => {
  const { waiting, ok } = await back();
  await wait(5_000);
  waiting[0].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

// N2413 (the reviews' F59r-2 = S59-4; the eighth look's B8-LA2-1): while the code question shows above the cover the
// server HAS answered - it asks for the code: the cover says nothing new and offers nothing (its 10 seconds say nothing
// while the question waits). When the question is over and the page is still covered, the cover says its checking
// sentence again - the heading's focus - and the question that now goes to the server has 10 seconds of its own.
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const CONFIRM = "POST /api/portal/auth/session/confirm";
function changes(el) {
  const seen = [];
  new MutationObserver(() => seen.push(el.textContent)).observe(el, { childList: true, characterData: true, subtree: true });
  return seen;
}
async function backToTheCode() {
  server = portalServer({ [SESSION]: session(), ...employeePages(), [CONFIRM]: { body: { status: "confirmed" } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  server.on(SESSION, PAUSED);
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(150);
  expect($("confirm-dlg").open).toBe(true);                    // above the cover
  expect(covered()).toBe(true);
}

test("the code question above the cover: 10 and 20 seconds pass - the cover says nothing new and offers no "
  + "Try again (N2413)", async () => {
  await backToTheCode();
  const said = changes($("away-p"));
  await wait(20_500);
  expect($("confirm-dlg").open).toBe(true);
  expect($("away-p").textContent).toBe(ASKING);
  expect(shown($("awayAgain"))).toBe(false);
  expect(said).toEqual([]);
  expect(document.activeElement).toBe($("cc"));
});

test("... the right code after 15 seconds: the question closes, the cover says its checking sentence again - once - "
  + "with the heading's focus; the new question has its own 10 seconds (N2413)", async () => {
  await backToTheCode();
  await wait(15_000);
  const waiting = [], ok = session();
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  const said = changes($("away-p"));
  $("cc").value = "123456";
  $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(150);
  expect($("confirm-dlg").open).toBe(false);
  expect(covered()).toBe(true);
  expect(document.activeElement).toBe($("away-h"));
  expect(said.filter((t) => t)).toEqual([ASKING]);              // emptied, then said once
  expect(waiting.length).toBeGreaterThanOrEqual(1);
  await wait(9_700);
  expect($("away-p").textContent).toBe(ASKING);
  await wait(400);
  expect($("away-p").textContent).toBe(NO_ANSWER);             // its own 10 seconds
  expect(shown($("awayAgain"))).toBe(true);
  for (const d of waiting) d.resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

// F59b-3 (the fronts' review of the second fix round): N2413's rule holds WHATEVER THE REASON - the cover does not stop
// the watch's own timer, so a session question can be sent, and fail, while the code question shows: answered 503, not
// answered at all, refused by Block. The cover says nothing new then either (the server has answered with that very
// question); once the right code closes it, still covered, the checking sentence comes back once, and a failure of the
// question sent then is said again.
const BLOCKED = "Sign-ins from this country are blocked.";
test.each([
  ["answered 503", { status: 503, body: { detail: "Busy." } }],
  ["not answered at all (no connection)", NETWORK],
  ["refused by Block", { status: 401, body: { detail: BLOCKED, code: "outside_country" } }],
])("the code question above the cover, the watch's own question %s meanwhile: the cover says nothing new and offers "
  + "no Try again, the code field keeps the focus; after the right code the checking sentence once, and the failure of "
  + "the question sent then is said (F59b-3)", async (_, failure) => {
  await backToTheCode();
  const said = changes($("away-p"));
  const asked = server.sent(SESSION).length;
  server.on(SESSION, failure);
  await wait(61_000);                                          // the watch's own minute: it asks, and that fails
  expect(server.sent(SESSION).length).toBeGreaterThan(asked);
  await wait(31_000);                                          // ... and asks again 30 seconds later
  expect($("confirm-dlg").open).toBe(true);
  expect($("away-p").textContent).toBe(ASKING);
  expect($("away-p").textContent).not.toContain(BLOCKED);
  expect(shown($("awayAgain"))).toBe(false);
  expect(said).toEqual([]);
  expect(document.activeElement).toBe($("cc"));
  const waiting = [];
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  $("cc").value = "123456";
  $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(150);
  expect($("confirm-dlg").open).toBe(false);
  expect(covered()).toBe(true);
  expect(document.activeElement).toBe($("away-h"));
  expect(said.filter((t) => t)).toEqual([ASKING]);              // the checking sentence once - nothing else
  for (const d of waiting) d.resolve({ status: 503, body: { detail: "Busy." } });
  await wait(150);
  expect($("away-p").textContent).toBe(NO_ANSWER);             // the question is over: its failure is said
  expect(shown($("awayAgain"))).toBe(true);
});

// N2410 (the reviews' F59r-6 with S59-3): a covered page still running puts the focus on the cover when it is neither
// in the cover nor in the code question - at "no answer" (its 10 seconds too); the place it had is given back at the
// uncover. A focus already on what the cover shows stays there.
test("a pagehide that led nowhere, the focus put on the body meanwhile, no answer for 10 seconds: the cover's heading "
  + "takes it; the place it had is given back at the 200 (N2410)", async () => {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const at = document.querySelector("#sideNav button:not([aria-current])");
  at.focus();
  const waiting = [], ok = session();
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  expect(document.activeElement).toBe($("away-h"));            // on the cover since the pagehide (N2416)
  document.activeElement.blur();                               // a click on the cover's background
  await wait(600);
  expect(waiting).toHaveLength(1);                             // the half-second question
  await wait(10_000);
  expect($("away-p").textContent).toBe(NO_ANSWER);
  expect(document.activeElement).toBe($("away-h"));
  waiting[0].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
  expect(document.activeElement).toBe(at);
});

test("... the focus on a shown 'Try again' when the cover's sentence changes (Block's refusal on the watch's next "
  + "question): it stays on that button (N2410)", async () => {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  server.on(SESSION, { status: 503, body: { detail: "Busy." } });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect($("away-p").textContent).toBe(NO_ANSWER);
  $("awayAgain").focus();
  server.on(SESSION, { status: 401, body: { detail: "Sign-ins from this country are blocked.", code: "outside_country" } });
  await wait(30_500);                                          // the watch asks again
  expect($("away-p").textContent).toBe("Sign-ins from this country are blocked.");
  expect(document.activeElement).toBe($("awayAgain"));
});

test("... left again with the focus on that shown 'Try again': back, the button goes with the checking words and the "
  + "heading takes the focus - a hidden button holds none (N2410)", async () => {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  server.on(SESSION, { status: 503, body: { detail: "Busy." } });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  $("awayAgain").focus();
  const waiting = [];
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  expect(document.activeElement).toBe($("awayAgain"));         // still shown: it keeps the focus
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  expect(shown($("awayAgain"))).toBe(false);
  expect(document.activeElement).toBe($("away-h"));
});
