import { focusBack } from "./hooks.js";
import { PRODUCT } from "./product.js";

// Phase 8, the user's Gate 2 choice G1 (`plan_p8_g1.md` R1-R9 with its security review's changes and its section 7,
// the manager's N2300-N2311): a page the browser gives back from its back-forward cache - Back or Forward to a console
// that was left, the whole page as it was, scripts and data, without asking the server - shows nothing of the account
// on the browser's word alone.
// * Covered on the way out (R1): at EVERY `pagehide` while this tab shows an account's screens (App says so before
//   paint: `showingAccount`), in the handler itself - one attribute on <html> and the cover shown, before the handler
//   returns. No framework render, no timer, no request stands between the event and the cover: the page enters the
//   browser's cache already covered. Where the focus was is read FIRST (a hidden control loses it), nothing said
//   (change 8) - and the cover's heading takes the focus there and then (N2416: the code question's field keeps it
//   when it shows and holds it), so a screen reader at the return meets the cover, never the control under it. The
//   sheet hides every element of the page but the cover and the code question (styles.css, change 1) - `visibility`,
//   so the page keeps its layout, scroll places and state.
// * Covered again on the way back (R2): `pageshow` with `persisted` - covered (a page whose `pagehide` did not run),
//   the focus to the code question's field if it shows, else to the cover's heading, and the session question asked
//   at once (the watch's own, `setAsker`).
// * Each cover moves the page's NUMBER (change 2); a session question carries the number that holds when it is SENT,
//   and only the 200 of a question of the number holding now takes the cover away (`uncover`, sessionWatch.js ask()) -
//   never an answer to a question sent before the page was left, nor a "Stay" answered late. The focus goes back to
//   where it was.
// * A `pagehide` that led nowhere (N2308 - a phone's browser may fire one without the page leaving): half a second
//   later the page asks by itself - a page frozen in the cache runs no timer; one still running and shown is
//   uncovered by the 200, its number not moved; one hidden stays covered until it is shown again (N2405). The timer
//   only asks.
// * No usable answer (R6): the cover says so and offers "Try again" (`noAnswer`); under Block the server's own
//   sentence stands in its place. A question with no answer at all for 10 seconds is said the same way (`asking`,
//   N2403) - said only: its late 200 still uncovers. Each sentence is heard once (N2417), by the cover's status line
//   alone - the heading is described by nothing (B8b-LN2-1); at a return, where a screen reader is told nothing by
//   itself, that line is emptied and written again 100 ms later (`sayAgain`, B8b-LN2-2). Another screen in the
//   account's place - signed out, another account (R4) - takes
//   the cover away once it is drawn (`screenReplaced`, change 10).
// * NOT CONFIRMED (the security review's S58-1): from the moment the cover is set until that 200 takes it away, the
//   page is not confirmed. A screen in the account's place lowers the cover but confirms nothing: when the account's
//   screens are drawn again from memory while the page is not confirmed - an account link's page and its Cancel, a
//   sign-out the server answered busy - the cover is set again FIRST (`showingAccount(true)`, App's layout effect,
//   before paint), a new number, so only the 200 of the watch's question at its restart takes it away. It ends with
//   that 200 (`uncover`) or a sign-in - the server's own answer for the account it opens (`confirmedBySignIn`): the
//   account's screens are never drawn again otherwise once the account has gone (an end, a sign-out, another
//   account).
// * While covered, keys reach only the code question (change 6, N2404): a hidden dialog's Tab trap, Escape, Ctrl+K, F8
//   hear nothing, at keydown, keyup and keypress; a hidden control that kept the focus is never pressed, typed into
//   or changed (its key's default cancelled); Tab, the body's keys (F5 reloads) and the cover's own keep theirs.
// * The cover is an alertdialog, modal, named by its heading and described by nothing (B8b-LN2-1 - the NVDA
//   experiment's LX-4, the manager's N2421): a screen reader keeps its copy of the page from before the leave, and the
//   first key under a cover that only hid the page read the control that had the focus then; a focus inside a dialog
//   is not taken for a return into that page. It is no `[role="dialog"]` - the history's refusal of moves under a
//   dialog (change 13) and the palette's Ctrl+K never meet it - and it writes no address.
// * G1b - a value shown only once (the review's changes 4 and 5, N2306, N2310): a screen that shows one says so while
//   it does (`holdSecret`). At the RETURN - in the `pageshow` handler, covered, before anything can uncover - each one
//   is dropped from the page and from memory, whatever the server answers then: never shown again; never at
//   `pagehide` (one that led nowhere must not take a key from a person who only went to their app). A screen of a
//   sign-in NOT FINISHED, or an account link's page (`unfinished`), is covered at `pagehide` though no account is
//   shown, and once covered never uncovered - no session question can confirm it: "This page was left", "Start
//   again" loads the page fresh; no code question shows above that cover (`data-away="left"`, F58r-2).
export const AWAY = "data-away";
export const COVER_TITLE = "Checking your sign-in";
export const COVER_ASKING = "This page is hidden until the server confirms that you are still signed in.";
export const COVER_NO_ANSWER = "The server did not answer, so your sign-in could not be checked. This page stays "
  + "hidden until it is.";
const TRY_AGAIN = "Try again";
export const LEFT_TITLE = "This page was left";
// ... its sentence, by kind (N2402 - F58r-8): the set-up of a sign-in; an account link's page (Start again does not go
// on to the password - the link does); the sign-in's "Save your recovery codes" (never saved - made again under Account)
export const LEFT_TEXT = "It is not shown again after you have left it. Start again to go on.";
export const LEFT_LINK = "It is not shown again after you have left it. To go on, open the link in your e-mail again.";
export const LEFT_CODES = "It is not shown again after you have left it. If you did not save your recovery codes, "
  + "start again and make new ones under Account.";
// ... the codes' session (the one their set-up's yes set) signed out when they are dropped at the return (N2418 - the
// security review's S59b-1): LEFT_CODES stays when that worked; refused or unanswered - the browser still signed in to
// it (C20's N2600, N2500's form)
export const LEFT_CODES_IN = "It is not shown again after you have left it. Signing that account out did not work: "
  + "this browser is still signed in to it. Sign in again, make new recovery codes under Account if you did not save "
  + "yours, then sign out.";
// ... and a set-up's yes that came after its page was left, signed out at once (N2408): what is true then (N2412 - the
// manager's words); its sign-out refused or unanswered - the browser still signed in to it (N2500)
export const LEFT_SET_UP_OUT = "It is not shown again after you have left it. Two-step sign-in was set up, but its "
  + "recovery codes were never shown: sign in again and make new ones under Account.";
export const LEFT_SET_UP_IN = "It is not shown again after you have left it. Two-step sign-in was set up, but its "
  + "recovery codes were never shown, and signing it out again did not work: this browser is still signed in to that "
  + "account. Sign in again, make new ones under Account, then sign out.";
const START_AGAIN = "Start again";
// where a signed-in screen's value was, after the return (G1b) - each screen adds how to get a new one
export const SHOWN_ONCE = "This was shown once and is not shown again after the page was left.";
const LED_NOWHERE_MS = 500;              // N2308
const NO_ANSWER_MS = 10_000;             // N2403: a covered page's question this long unanswered is said to be
const SAY_AGAIN_MS = 100;                // B8b-LN2-2: a return's sentence, written again this long after it is emptied
const SHOWN_OVER = ".over-cover";        // the code question (ConfirmNetwork's dialog): shown above the cover (R5)

let installed = false;
let showing = false;                     // this tab shows an account's screens (App, before paint)
let number = 0;                          // moves each time the cover is set
let focusBefore = null;                  // where the focus was when the page was left
let asker = null;                        // the session watch's question, while it runs
let timer = null;
let cover = null;                        // {root, heading, text, button}
const secrets = new Set();               // the screens that show a value shown only once now: {drop, unfinished}
let left = false;                        // a sign-in not finished, or a link's page, was covered: for good
let leftSaid = LEFT_TEXT;                // ... and its cover's sentence, taken from its screen as it is left (N2402)
let unconfirmed = false;                 // covered since the server last confirmed the sign-in (S58-1)
let lines = [];                          // where the values dropped at the return stand now (F58r-1)
let unanswered = null;                   // the covered page's last question not answered yet: {at, timer} (N2403)
let saying = COVER_ASKING;               // the sentence the cover says now - its status line's, but while a return's
                                         // line is emptied (B8b-LN2-2)
let wroteAtLeave = false;                // this leaving's pagehide wrote the cover's words (a page left for good)
let again = null;                        // the return's sentence, written again 100 ms later (B8b-LN2-2)

const html = () => document.documentElement;
export const awayNumber = () => number;
export const isCovered = () => html().hasAttribute(AWAY);
// a node of the cover - the page's own, above the page: no place of the page. What a control of the page holds open
// stays open under it (F59b-5: the alerts bell, whose entry takes the focus back when the cover goes)
export const inCover = (node) => Boolean(cover && node instanceof Node && cover.root.contains(node));
// a sign-in not finished, or a link's page, was covered for good (G1b): never shown again - an answer that comes for it
// now is one for a sign-in the page has left (N2408)
export const isLeft = () => left;
// App, in a layout effect - before paint: the tab shows an account's screens now, or not. Shown again while the page
// is not confirmed (S58-1): covered first
export function showingAccount(yes) {
  showing = Boolean(yes);
  if (showing && unconfirmed && !isCovered()) coverAgain();
}
// A sign-in finished in this tab (App's handleSession): the server has just answered for the account it opens - nothing
// is left to confirm (S58-1)
export function confirmedBySignIn() {
  unconfirmed = false;
}
// the watch's question; what it returns lets it go - only its own
export function setAsker(ask) {
  asker = ask;
  return () => { if (asker === ask) asker = null; };
}

// A screen shows a value shown only once (G1b): `drop` takes it from the page and from memory at a return from the
// cache; `unfinished` - a sign-in not finished or a link's page - is covered for good. What it returns lets it go.
// `drop` returns the element that will carry the line said in the value's place - or the control that line describes
// (several: an array): at the uncover the focus goes there (F58r-1). `left`: an unfinished screen's sentence on its
// cover - its kind's (N2402); the set-up's by default
export function holdSecret(drop, { unfinished = false, left: said = LEFT_TEXT } = {}) {
  const entry = { drop, unfinished, said };
  secrets.add(entry);
  return () => { secrets.delete(entry); };
}
const unfinishedShown = () => [...secrets].find((entry) => entry.unfinished) || null;

// The product's mark (icons.jsx Mark, N702) - drawn here without React: the cover is the page's own
function mark() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const attrs = { class: "mark", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.75",
                  "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  const draw = (tag, a) => {
    const el = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(a)) el.setAttribute(k, v);
    svg.append(el);
  };
  draw("path", { d: "M12 3 21.5 20h-19Z" });
  draw("circle", { cx: "12.8", cy: "9.3", r: "0.9" });
  draw("path", { d: "M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1" });
  return svg;
}
const el = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  node.append(...children);
  return node;
};

// R7: a screen of its own - the mark and the product's name, one heading, one sentence, at most one button. B8b-LN2-1
// (LX-4, N2421): its root is an alertdialog, modal, named by its heading and described by nothing - a screen reader
// gives a dialog's description at every entry, and the sentence would come twice - set here once: the root is hidden
// whenever the page is not covered, so nothing of it is exposed then. The section names nothing, the heading is
// described by nothing: every sentence is said by the status line alone
function build() {
  const heading = el("h1", { class: "login-title", id: "away-title", tabindex: "-1", text: COVER_TITLE });
  const text = el("p", { class: "login-sub", id: "away-text", role: "status", text: COVER_ASKING });
  const button = el("button", { type: "button", class: "primary-btn", text: TRY_AGAIN });
  button.hidden = true;
  button.addEventListener("click", tryAgain);
  const brand = el("div", { class: "brandmark" }, mark(), el("div", {}, el("div", { class: "title", text: PRODUCT })));
  const box = el("section", { class: "login-card panel" },
                 el("div", { class: "panel-body" }, brand, el("div", { class: "login-divider", "aria-hidden": "true" }),
                    heading, text, button));
  const root = el("div", { class: "away-cover", role: "alertdialog", "aria-modal": "true",
                           "aria-labelledby": "away-title" }, box);
  root.hidden = true;
  return { root, heading, text, button };
}

// The cover's sentence, by its status line alone - a sentence that changes on a cover that shows is said once
// (N2417 - the eighth look's B8-LN-3): nothing else on the cover says it (the heading is described by nothing)
function say(sentence, offer) {
  if (!cover) return;
  saying = sentence;
  put(cover.text, sentence);
  cover.button.hidden = !offer;
}
// words written only when they change (F59b-1 - the portal's put(), N2417): the heading holds the focus from the
// pagehide on (N2416), and the same words written again at the return are a name change of the focused heading, which a
// screen reader says again. What it returns: it wrote
function put(node, text) {
  if (node.textContent === text) return false;
  node.textContent = text;
  return true;
}
// the cover's words for a page that is never shown again (G1b) - set before the cover is (pagehide) or kept (pageshow).
// What it returns: the heading's or the button's words were written (B8b-LN2-2)
function sayLeft() {
  if (!cover) return false;
  const heading = put(cover.heading, LEFT_TITLE);
  const button = put(cover.button, START_AGAIN);
  say(leftSaid, true);
  return heading || button;
}
// N2412 (the security review's S59-2): a page left for good whose set-up's late yes was signed out (N2408) - its cover
// says what is true now, heard once; kept at a later return (its sign-in's screen has gone). Nothing on a page not left
export function leftSays(sentence) {
  if (!left || leftSaid === sentence) return;
  leftSaid = sentence;
  say(sentence, true);
}

// B8b-LN2-2 (LX-4's way b, N2421): at a real return from the cache a screen reader is told nothing of the cover by
// itself - the browser sends no focus event at a restore, and the heading has had the focus since the pagehide
// (N2416). So the status line is emptied at once and its sentence written again 100 ms later: heard once. Not while the
// code question shows (it would be said over it), and written only if the page is still covered under this return's
// number and the code question has not come meanwhile - an answer that uncovered first has put the checking sentence
// back into the hidden line (leave), unheard
function sayAgain() {
  clearTimeout(again);
  if (!cover || questionShows()) return;
  const at = number;
  cover.text.textContent = "";
  again = setTimeout(() => {
    again = null;
    if (isCovered() && number === at && !questionShows()) put(cover.text, saying);
  }, SAY_AGAIN_MS);
}
// the code question shows above the cover - above a CHECKING cover only (F58r-2: never above a page left for good)
function questionShows() {
  return !left && Boolean(document.querySelector(SHOWN_OVER));
}

// the attribute's value: "left" for a page left for good - the sheet then shows no code question above the cover
// (F58r-2: only "Start again" leads on there)
function coverNow() {
  html().setAttribute(AWAY, left ? "left" : "");
  number += 1;
  unconfirmed = true;
  stopWaiting();
  if (cover) cover.root.hidden = false;
}

// S58-1: the account's screens drawn again from memory while the page is not confirmed - after a screen took their
// place and gave it back (its leave() put the words back to checking): covered again, a new number, the focus as at
// a return (the code question's field when it shows, else the heading); nothing asked here - the watch's first
// question at its restart carries the new number
function coverAgain() {
  focusBefore = document.activeElement;
  coverNow();
  (document.querySelector(`${SHOWN_OVER} input`) || cover?.heading)?.focus();
}

function leave() {
  clearTimeout(timer);
  stopWaiting();
  html().removeAttribute(AWAY);
  left = false;
  lines = [];
  if (cover) {
    cover.root.hidden = true;
    cover.heading.textContent = COVER_TITLE;
    cover.button.textContent = TRY_AGAIN;
    say(COVER_ASKING, false);
  }
}

// N2416 (the eighth look's B8-LN-1 - change 8's "nothing moved" withdrawn for it): the cover takes the focus as it is
// set, in the handler that sets it - `pagehide` too: the page goes into the browser's cache with the focus on the
// cover's heading, so at the return a screen reader is handed the cover, never the control hidden under it (NVDA read
// a person's name before the cover's heading). Not when the code question shows above a checking cover and holds the
// focus: it stays in its field. Where it was is read before (`focusBefore`) and given back at the uncover
function takeFocus() {
  if (!left && document.activeElement?.closest(SHOWN_OVER)) return;
  cover?.heading.focus();
}

function onPageHide() {
  wroteAtLeave = false;                                       // (B8b-LN2-2: this leaving's)
  const unfinished = unfinishedShown();
  if (!showing && !unfinished) return;
  if (!isCovered()) focusBefore = document.activeElement;     // first: where the focus was (change 8) ...
  if (unfinished) {                                           // G1b: covered for good - its words before it shows
    left = true;
    leftSaid = unfinished.said;
    wroteAtLeave = sayLeft();
  }
  coverNow();
  takeFocus();                                                // ... then the cover has it (N2416)
  clearTimeout(timer);
  if (!left) timer = setTimeout(() => asker?.(), LED_NOWHERE_MS);    // N2308: only a page still running asks
}

function onPageShow(e) {
  if (!e.persisted || (!showing && !left && !unfinishedShown())) return;
  if (!isCovered()) focusBefore = document.activeElement;     // a page whose pagehide did not run
  clearTimeout(timer);
  const unfinished = unfinishedShown();
  if (unfinished) {
    left = true;
    leftSaid = unfinished.said;
  }
  if (left) sayLeft();
  else say(COVER_ASKING, false);
  coverNow();
  lines = [];
  for (const entry of [...secrets]) {                         // G1b (N2310): at the return, before any answer
    lines.push(...[entry.drop()].flat().filter((line) => line instanceof Element));
  }
  (left ? cover?.heading : document.querySelector(`${SHOWN_OVER} input`) || cover?.heading)?.focus();
  // B8b-LN2-2: the cover's sentence heard once - unless this leaving's pagehide wrote the cover's words (the first
  // return of a page left for good, which a screen reader reads by itself: said twice then - LX runs 15, 18)
  if (!wroteAtLeave) sayAgain();
  wroteAtLeave = false;
  if (!left) asker?.();
}

// "Try again" (R6): asks at once - the cover checks again; with no question left to ask - or "Start again" on a page
// that is never shown again (G1b) - the page is loaded fresh, the cover kept until the page itself is replaced:
// nothing but the server's 200 or a screen in the account's place uncovers (the manager's F58-2 - taken off here, the
// page under it showed while the load took, for good if it failed)
// F58r-9: the sentence is heard ONCE - it changes here and the status line says it; the heading takes the focus
// described by nothing (B8b-LN2-1: it never is)
// N2418: on a page left for good, what is still held there goes first (after a pagehide that led nowhere it is - the
// portal's startAgain does the same): the recovery codes of a sign-in sign their session out, the request sent before
// the load (its answer is not waited for)
function tryAgain() {
  if (left || !asker) {
    if (left) for (const entry of [...secrets]) entry.drop();
    window.location.reload();
    return;
  }
  cover.heading.focus();                 // the button goes while it asks: the focus is not dropped
  say(COVER_ASKING, false);
  asker();
}

// The session question's 200 for this tab's account (R3): only for the number that holds now - the question was sent
// after the page came back - and only while the page is VISIBLE (N2405, the security review's S58-3): a page hidden -
// on its way into the cache, N2308's half-second question answered after the browser had hidden it - stays covered;
// shown again, the watch asks at `visibilitychange` and that answer uncovers. The focus goes back where it was,
// unless the person has moved it meanwhile.
// F58r-1 with N2407 (the eighth look's B8-LA1-2): whenever a value was dropped at this return, the line said in its
// place takes the focus - the first in the page's order still in it, scrolled into view - WHATEVER had it before (the
// rail's link, a control still in the page): the lost value is the news of the return, and a screen reader reads a
// focused line (a live region shown again already filled is not read). Unless it cannot go there - the open phone
// drawer holds the page behind it (inert): back where it was. None dropped: back where it was, without scrolling.
export function uncover(at) {
  if (left || at !== number || !isCovered() || document.visibilityState !== "visible") return false;
  const now = document.activeElement;
  const lost = !now || now === document.body || Boolean(cover?.root.contains(now));
  const line = droppedLine();
  leave();
  unconfirmed = false;
  if (lost) {
    if (line && !line.closest("[inert]")) line.focus();
    if (document.activeElement !== line) focusBack(focusBefore, { byPointer: true });
  }
  focusBefore = null;
  return true;
}
// the line said in the place of a value dropped at the return - the first in the page's order still in it - or null
function droppedLine() {
  const shown = lines.filter((line) => line.isConnected);
  shown.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  return shown[0] || null;
}

// N2403 (both apps): the session watch asks (sessionWatch.js ask(), as it sends): on a covered page a question with no
// answer for 10 seconds - neither answer nor error: no request has a time limit of its own - makes the cover say what it
// says for no answer, with "Try again". It only SAYS: the question stays on its way and its 200 still uncovers while
// its number holds; "Try again" asks a new one. Not while the code question shows (the server has answered: it asks for
// the code). Cleared when the cover goes or is set again. What it returns: the answer came.
// N2413 (the fronts' F59r-3): a question paused for the code is sent again inside api.js once the code is right - no
// new ask(): when the code question is over, the question still on its way gets its own 10 seconds from then
// (`questionClosed`)
export function asking(at) {
  if (left || at !== number || !isCovered()) return () => {};
  stopWaiting();
  const question = { at, timer: null };
  wait(question);
  unanswered = question;
  return () => {
    clearTimeout(question.timer);
    if (unanswered === question) unanswered = null;
  };
}
// its 10 seconds, from now
function wait(question) {
  clearTimeout(question.timer);
  question.timer = setTimeout(() => noAnswer(question.at), NO_ANSWER_MS);
}
function stopWaiting() {
  if (unanswered) clearTimeout(unanswered.timer);
  unanswered = null;
}

// No usable answer to a question of the number that holds now (R6): the cover stays and says so - `sentence`: the
// server's own, under Block; else the plan's. N2413: while the code question shows above the cover it says nothing new
// and offers nothing - the server has answered there: it asks for the code (the ten seconds, a failure, Block's)
export function noAnswer(at, sentence = "") {
  if (left || at !== number || !isCovered() || document.querySelector(SHOWN_OVER)) return;
  say(sentence || COVER_NO_ANSWER, true);              // N2417: heard once - the status alone (B8-LN-3)
  regainCover();
}

// N2410 (the fronts' F59r-6 with the security review's S59-3): a covered page that still runs puts the focus on the
// cover whenever it is neither in the cover nor in the code question - when the cover says "no answer" (the ten
// seconds too), and when the code question closes while the page is still covered (its dialog gives the focus back to
// its opener, hidden under the cover: a browser drops it to the body). A hidden control then holds no focus - nothing
// is typed into it by a soft keyboard, an input method or a paste - and a screen reader is on the cover. The place it
// had (a control of the page - jsdom's way; the body is none) is kept and given back at the uncover, as after a return.
// F59b-2 (the portal's awayFocus): a HIDDEN "Try again" is no place on the cover - the code question's dialog gives the
// focus back to it when it was shown, then questionClosed hides it, and a browser drops that focus to the body - nor is
// it a place to give back
function regainCover() {
  if (!cover || !isCovered()) return;
  const now = document.activeElement;
  const onCover = Boolean(now && cover.root.contains(now) && !(now === cover.button && cover.button.hidden));
  if (onCover || (now && !left && now.closest(SHOWN_OVER))) return;
  if (now && now !== document.body && now !== html() && !cover.root.contains(now)) focusBefore = now;
  cover.heading.focus();
}
// App: the code question is over (answered, here or in another tab) - while the page is still covered (N2413, N2410):
// the cover says its checking sentence again (heard once), the focus goes to it, and the question that now goes to the
// server - the one paused for the code, sent again - has its own 10 seconds; none on its way: one is asked, as "Try
// again" would. With no watch to ask, the cover keeps what it says - and a return's sentence the code question held
// back is written now (B8b-LN2-2)
export function questionClosed() {
  if (!cover || left || !isCovered()) return;
  if (!unanswered && !asker) {
    put(cover.text, saying);
    regainCover();
    return;
  }
  say(COVER_ASKING, false);
  regainCover();
  if (unanswered) wait(unanswered);
  else asker();
}

// Another screen has taken the account's place - signed out, another account, no department, a link's page, the
// card of a page that could not be drawn, the "Signing out" card (R4, change 10): drawn by now, it holds nothing of the
// account - the cover goes, but nothing is confirmed (S58-1): the account's screens drawn again cover again
export function screenReplaced() {
  if (left) return;                      // never shown again: "Start again" alone (G1b)
  if (isCovered()) leave();
  focusBefore = null;
}

// change 6 with N2404 (F58r-6 - both apps' one rule): while covered, a key reaches only the code question - at keydown,
// keyup and keypress no listener of the page hears one (a hidden dialog's Tab trap or Escape - the dialogs listen on
// the document -, Ctrl+K, F8, the bell). Its DEFAULT is cancelled where it could press, type into or change a hidden
// control that kept the focus (a target outside the cover that is an element of the page other than body / html), Tab
// excepted - the browser moves the focus into what is shown. The body's keys and the cover's own keep their defaults:
// F5 and Ctrl+R reload, Enter and Space press "Try again".
function onKey(e) {
  if (!isCovered()) return;
  const target = e.target instanceof Element ? e.target : null;
  if (!left && target?.closest(SHOWN_OVER)) return;          // (under "This page was left" it is hidden: F58r-2)
  e.stopImmediatePropagation();
  if (e.key === "Tab" || !target || target === document.body || target === html()
      || cover?.root.contains(target)) return;
  e.preventDefault();
}

// FOR THE TESTS' SETUP ONLY (test/setup.js, after each test): what loading the page afresh gives - no cover, nothing
// held, nobody shown. A call from the console would undo a cover that only a reload may end (F58-2;
// awayFresh.test.js pins that only the setup calls it).
export function pageLoadedAfresh() {
  left = false;
  unconfirmed = false;
  wroteAtLeave = false;
  clearTimeout(again);
  leave();
  focusBefore = null;
  showing = false;
  secrets.clear();
}

// main.jsx, at module scope - before the first draw (change 9)
export function installAway() {
  if (installed) return;
  installed = true;
  cover = build();
  document.body.append(cover.root);
  window.addEventListener("pagehide", onPageHide);
  window.addEventListener("pageshow", onPageShow);
  for (const type of ["keydown", "keyup", "keypress"]) window.addEventListener(type, onKey, true);
}
