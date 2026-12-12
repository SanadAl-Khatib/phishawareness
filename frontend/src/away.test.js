// Phase 8, the user's Gate 2 choice G1a (plan_p8_g1.md with its security review and section 7, N2300-N2311): a page
// the browser gives back from its back-forward cache shows nothing of the account on the browser's word alone. The
// console covers the page IN its `pagehide` handler - one attribute on <html> and its own cover, set before the
// handler returns, nothing moved, nothing said - and again at `pageshow` with `persisted`, where it asks at once;
// each cover moves the page's number, and only the answer to a question sent under the number that holds now takes
// the cover away. No answer: the cover says so, with "Try again". While covered, keys reach only the cover and the
// code question. The module as main.jsx installs it, before the first draw.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { COVER_ASKING, COVER_NO_ANSWER, COVER_TITLE, LEFT_CODES, LEFT_CODES_IN, LEFT_LINK, LEFT_TEXT, LEFT_TITLE,
         asking, awayNumber, holdSecret, installAway, isCovered, leftSays, noAnswer, pageLoadedAfresh, questionClosed,
         screenReplaced, setAsker, showingAccount, uncover } from "./away.js";

installAway();
const page = (type, persisted) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: persisted });
  return e;
};
const cover = () => document.querySelector(".away-cover");
const heading = () => cover().querySelector("h1");
const said = () => cover().querySelector("[role=status]").textContent;
const tryAgain = () => cover().querySelector("button");
function aButton() {
  const button = document.createElement("button");
  button.textContent = "Export";
  document.body.append(button);
  button.focus();
  return button;
}
// the page's visibility as the browser says it (jsdom's own: "visible")
const seenAs = (state) => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
// what is written into a node, write by write, since the last reading - "" where it was emptied (B8b-LN2-2)
const observers = [];
function writesOf(node) {
  const watch = new MutationObserver(() => {});
  watch.observe(node, { childList: true, characterData: true, subtree: true });
  observers.push(watch);
  return () => watch.takeRecords().map((r) => (r.type === "characterData" ? r.target.data
    : [...r.addedNodes].map((n) => n.textContent).join("")));
}
// the code question, shown above the cover (ConfirmNetwork's dialog): its box and its field
function codeQuestion() {
  const box = document.createElement("div");
  box.className = "over-cover";
  const field = document.createElement("input");
  box.append(field);
  document.body.append(box);
  return box;
}
afterEach(() => {
  vi.useRealTimers();
  setAsker(null);
  delete document.visibilityState;
  observers.splice(0).forEach((watch) => watch.disconnect());
  document.body.querySelectorAll("button:not(.away-cover button), .over-cover").forEach((el) => el.remove());
});

describe("covered on the way out (R1)", () => {
  test("pagehide while an account is shown: covered in the handler itself - the cover's heading takes the focus there "
    + "(N2416), nothing said; the focus goes back at the uncover", () => {
    const button = aButton();
    showingAccount(true);
    const before = awayNumber();
    let inLaterListener = null;
    const later = () => { inLaterListener = isCovered() && !cover().hidden && document.activeElement === heading(); };
    window.addEventListener("pagehide", later, { once: true });
    window.dispatchEvent(page("pagehide", true));
    expect(inLaterListener).toBe(true);                               // set before any later listener runs
    expect(document.documentElement.hasAttribute("data-away")).toBe(true);
    expect(cover().hidden).toBe(false);
    expect(awayNumber()).toBe(before + 1);
    expect(heading()).toHaveFocus();                                  // the page's control holds nothing (B8-LN-1) ...
    expect(said()).toBe(COVER_ASKING);                                // ... and the words already there: nothing said
    expect(heading()).toHaveTextContent(COVER_TITLE);
    uncover(awayNumber());
    expect(button).toHaveFocus();                                     // where it was, read before it moved
  });

  test("N2416: the code question shows above a checking cover and holds the focus - it keeps it; shown but not holding "
    + "it - the heading; a page left for good - the heading (no question shows above that cover)", () => {
    showingAccount(true);
    const box = document.createElement("div");
    box.className = "over-cover";
    const field = document.createElement("input");
    box.append(field);
    document.body.append(box);
    field.focus();
    window.dispatchEvent(page("pagehide", true));
    expect(field).toHaveFocus();
    uncover(awayNumber());
    const button = aButton();
    window.dispatchEvent(page("pagehide", true));
    expect(heading()).toHaveFocus();
    uncover(awayNumber());
    expect(button).toHaveFocus();
    showingAccount(false);
    field.focus();
    const forget = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    expect(heading()).toHaveFocus();
    forget();
    pageLoadedAfresh();
  });

  test("every pagehide, whatever `persisted` says; never while no account is shown", () => {
    showingAccount(true);
    window.dispatchEvent(page("pagehide", false));
    expect(isCovered()).toBe(true);
    uncover(awayNumber());
    showingAccount(false);
    window.dispatchEvent(page("pagehide", true));
    expect(isCovered()).toBe(false);
    expect(cover().hidden).toBe(true);
  });
});

describe("covered again on the way back, and asked at once (R2)", () => {
  test("pageshow with persisted: covered, its own number, the question asked once, the focus on the heading", () => {
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(true);
    const before = awayNumber();
    window.dispatchEvent(page("pageshow", true));                    // a page whose pagehide did not run
    expect(isCovered()).toBe(true);
    expect(awayNumber()).toBe(before + 1);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(heading()).toHaveFocus();
    uncover(awayNumber());
  });

  test("the code question shows: the focus goes to its field", () => {
    setAsker(vi.fn());
    showingAccount(true);
    const box = document.createElement("div");
    box.className = "over-cover";
    const field = document.createElement("input");
    box.append(field);
    document.body.append(box);
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(field).toHaveFocus();
    uncover(awayNumber());
  });

  test("pageshow without persisted, and a tab shown again, cover nothing (R9)", () => {
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(true);
    window.dispatchEvent(page("pageshow", false));
    document.dispatchEvent(new Event("visibilitychange"));
    expect(isCovered()).toBe(false);
    expect(ask).not.toHaveBeenCalled();
  });
});

describe("uncovered only by the answer to a question of the number that holds now (R3)", () => {
  test("a question sent before the page came back never uncovers; one sent after does - the focus back", () => {
    const button = aButton();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const sentBefore = awayNumber();
    window.dispatchEvent(page("pageshow", true));
    expect(uncover(sentBefore)).toBe(false);
    expect(isCovered()).toBe(true);
    expect(uncover(awayNumber())).toBe(true);
    expect(isCovered()).toBe(false);
    expect(cover().hidden).toBe(true);
    expect(button).toHaveFocus();                                     // back where it was when the page was left
  });

  test("N2308: a pagehide that led nowhere asks by itself half a second later - its answer uncovers", () => {
    vi.useFakeTimers();
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(true);
    const button = aButton();
    window.dispatchEvent(page("pagehide", true));
    expect(heading()).toHaveFocus();                                  // taken in the handler: no later move (N2416)
    vi.advanceTimersByTime(499);
    expect(ask).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(isCovered()).toBe(true);                                   // the timer only asks
    expect(heading()).toHaveFocus();
    expect(uncover(awayNumber())).toBe(true);
    expect(button).toHaveFocus();
  });

  test("N2405 (S58-3): the 200 takes the cover away only while the page is visible - a hidden page stays covered",
    () => {
      showingAccount(true);
      window.dispatchEvent(page("pagehide", true));
      seenAs("hidden");
      expect(uncover(awayNumber())).toBe(false);
      expect(isCovered()).toBe(true);
      expect(cover().hidden).toBe(false);
      seenAs("visible");
      expect(uncover(awayNumber())).toBe(true);                        // shown again: the next 200 does
    });

  test("nothing else uncovers: another screen in the page's place does (R4)", () => {
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    screenReplaced();
    expect(isCovered()).toBe(false);
    expect(cover().hidden).toBe(true);
  });
});

describe("no usable answer: the cover stays and says so (R6)", () => {
  test("the second sentence and Try again, which asks at once; the next return starts as checking", async () => {
    vi.useFakeTimers();
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    noAnswer(awayNumber() - 1);                                       // an older question's failure: nothing
    expect(said()).toBe(COVER_ASKING);
    expect(tryAgain().hidden).toBe(true);
    noAnswer(awayNumber());
    expect(said()).toBe(COVER_NO_ANSWER);
    expect(tryAgain().hidden).toBe(false);
    expect(tryAgain()).toHaveTextContent("Try again");
    tryAgain().click();
    expect(ask).toHaveBeenCalledTimes(1);
    window.dispatchEvent(page("pageshow", true));
    expect(tryAgain().hidden).toBe(true);
    vi.advanceTimersByTime(100);                                      // the return's line, written again (B8b-LN2-2)
    expect(said()).toBe(COVER_ASKING);
    uncover(awayNumber());
  });

  test("F58r-9: \"Try again\" - the sentence heard once: the heading takes the focus and the status says it; at a return "
    + "the status says it once too - emptied, then written again 100 ms later (B8b-LN2-2); the heading described by "
    + "nothing", () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    noAnswer(awayNumber());
    const written = writesOf(cover().querySelector("[role=status]"));
    tryAgain().click();
    expect(heading()).toHaveFocus();
    expect(heading()).toHaveAccessibleDescription("");
    expect(written()).toEqual([COVER_ASKING]);                        // said once, by the status
    window.dispatchEvent(page("pageshow", true));                    // away again, and back
    expect(heading()).toHaveFocus();
    expect(heading()).toHaveAccessibleDescription("");
    vi.advanceTimersByTime(100);
    expect(written()).toEqual(["", COVER_ASKING]);                    // said once, by the status
    uncover(awayNumber());
  });

  test("N2417 (B8-LN-3) with B8b-LN2-2: at a return the sentence is said once - the status emptied, written again 100 "
    + "ms later; the change to \"no answer\" once - by the status alone; the heading never described, fresh or not",
  () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    const written = writesOf(cover().querySelector("[role=status]"));
    window.dispatchEvent(page("pagehide", true));
    expect(written()).toEqual([]);                                    // a leaving says nothing
    window.dispatchEvent(page("pageshow", true));
    expect(heading()).toHaveFocus();
    expect(heading()).toHaveAccessibleDescription("");
    vi.advanceTimersByTime(100);
    expect(written()).toEqual(["", COVER_ASKING]);                    // once, by the status
    noAnswer(awayNumber());
    noAnswer(awayNumber());                                           // the same failure again: nothing new
    expect(written()).toEqual([COVER_NO_ANSWER]);
    expect(heading()).toHaveAccessibleDescription("");
    window.dispatchEvent(page("pagehide", true));                    // left again while it says so, and back:
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([COVER_ASKING, "", COVER_ASKING]);      // (the first two in the return's own task)
    expect(heading()).toHaveAccessibleDescription("");
    uncover(awayNumber());
    window.dispatchEvent(page("pagehide", true));                    // a fresh cover: described by nothing
    expect(heading()).toHaveAccessibleDescription("");
    uncover(awayNumber());
    showingAccount(false);                                            // a page left for good: the same
    const forget = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    expect(heading()).toHaveAccessibleDescription("");
    window.dispatchEvent(page("pageshow", true));
    expect(heading()).toHaveAccessibleDescription("");
    forget();
    pageLoadedAfresh();
  });

  test("F59b-1: at a return nothing is written again on the focused heading - its words, its button's, its "
    + "attributes (it is described by nothing, B8b-LN2-1) - on a page left for good and on a checking cover alike (the "
    + "portal's put())", () => {
    // what is written on the heading (its words, its attributes) and on the button's words while the page comes back
    const watching = () => {
      const watch = new MutationObserver(() => {});
      watch.observe(heading(), { childList: true, characterData: true, subtree: true, attributes: true });
      watch.observe(tryAgain(), { childList: true, characterData: true, subtree: true });
      return () => {
        const records = watch.takeRecords();
        watch.disconnect();
        return records.map((r) => (r.type === "attributes" ? r.attributeName : r.type));
      };
    };
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));                    // the heading has the focus from here (N2416)
    expect(heading()).toHaveFocus();
    let written = watching();
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([]);                                    // the same words are not written again
    expect(heading()).toHaveTextContent(LEFT_TITLE);
    expect(tryAgain()).toHaveTextContent("Start again");
    expect(heading()).toHaveAccessibleDescription("");
    expect(heading()).toHaveFocus();
    forget();
    pageLoadedAfresh();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    written = watching();
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([]);                                    // nor any of its attributes
    expect(heading()).toHaveAccessibleDescription("");
    uncover(awayNumber());
  });

  test("N2403: a covered page's question with no answer for 10 seconds - the cover says so, with Try again; it only "
    + "says: the late 200 still uncovers", () => {
    vi.useFakeTimers();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const answered = asking(awayNumber());
    vi.advanceTimersByTime(9_999);
    expect(said()).toBe(COVER_ASKING);
    expect(tryAgain().hidden).toBe(true);
    vi.advanceTimersByTime(1);
    expect(said()).toBe(COVER_NO_ANSWER);
    expect(tryAgain().hidden).toBe(false);
    expect(isCovered()).toBe(true);                                   // nothing but the 200 uncovers
    answered();
    expect(uncover(awayNumber())).toBe(true);
  });

  test("N2403: answered within the 10 seconds, the code question shown (the server asks for the code), or a page not "
    + "covered - nothing said", () => {
    vi.useFakeTimers();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const answered = asking(awayNumber());
    vi.advanceTimersByTime(5_000);
    answered();
    vi.advanceTimersByTime(10_000);
    expect(said()).toBe(COVER_ASKING);
    const box = document.createElement("div");
    box.className = "over-cover";
    document.body.append(box);
    asking(awayNumber());
    vi.advanceTimersByTime(10_000);
    expect(said()).toBe(COVER_ASKING);
    box.remove();
    uncover(awayNumber());
    asking(awayNumber());                                             // not covered: no timer
    window.dispatchEvent(page("pagehide", true));
    vi.advanceTimersByTime(10_000);
    expect(said()).toBe(COVER_ASKING);
    uncover(awayNumber());
  });

  test("N2410 (F59r-6, S59-3): \"no answer\" on a page still running - the focus neither in the cover nor in the code "
    + "question goes to the cover's heading; the place it had is given back at the uncover", () => {
    const button = aButton();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));                    // led nowhere: the page still runs
    document.activeElement.blur();                                    // fell off the cover (a click on its blank part)
    noAnswer(awayNumber());
    expect(heading()).toHaveFocus();
    const other = aButton();
    other.focus();                                                    // a control of the page took it (jsdom lets it)
    asking(awayNumber());
    noAnswer(awayNumber());
    expect(heading()).toHaveFocus();
    tryAgain().focus();                                               // in the cover: stays
    noAnswer(awayNumber());
    expect(tryAgain()).toHaveFocus();
    const box = document.createElement("div");
    box.className = "over-cover";
    const field = document.createElement("input");
    box.append(field);
    document.body.append(box);
    field.focus();                                                    // in the code question: stays
    noAnswer(awayNumber());
    expect(field).toHaveFocus();
    box.remove();
    tryAgain().focus();
    expect(uncover(awayNumber())).toBe(true);
    expect(other).toHaveFocus();                                      // the place it had
    expect(button).not.toHaveFocus();
  });

  test("N2413: while the code question shows, the cover says nothing new and offers nothing - a failure, Block's "
    + "sentence, the ten seconds", () => {
    vi.useFakeTimers();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const box = document.createElement("div");
    box.className = "over-cover";
    document.body.append(box);
    asking(awayNumber());
    noAnswer(awayNumber());
    noAnswer(awayNumber(), "This network is outside the countries your organisation trusts.");
    vi.advanceTimersByTime(10_000);
    expect(said()).toBe(COVER_ASKING);
    expect(tryAgain().hidden).toBe(true);
    box.remove();
    uncover(awayNumber());
  });

  test("N2413 (F59r-3): the code question over while still covered - the checking sentence again, heard once; the "
    + "question still on its way (sent again) has its own 10 seconds from then; its answer ends them", async () => {
    vi.useFakeTimers();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    noAnswer(awayNumber());                                            // said before the code question came
    const box = document.createElement("div");
    box.className = "over-cover";
    document.body.append(box);
    const answered = asking(awayNumber());                            // the question, paused for the code
    vi.advanceTimersByTime(15_000);
    expect(said()).toBe(COVER_NO_ANSWER);                             // nothing new under the code question
    box.remove();
    const status = cover().querySelector("[role=status]");
    const changes = [];
    const observer = new MutationObserver(() => changes.push(status.textContent));
    observer.observe(status, { childList: true, characterData: true, subtree: true });
    questionClosed();                                                 // right code: the question goes again
    expect(said()).toBe(COVER_ASKING);
    expect(tryAgain().hidden).toBe(true);
    expect(heading()).toHaveFocus();
    expect(heading()).toHaveAccessibleDescription("");                // said once - by the status
    await Promise.resolve();
    expect(changes).toEqual([COVER_ASKING]);
    vi.advanceTimersByTime(9_999);
    expect(said()).toBe(COVER_ASKING);
    vi.advanceTimersByTime(1);
    expect(said()).toBe(COVER_NO_ANSWER);                             // its own 10 seconds
    await Promise.resolve();
    observer.disconnect();
    expect(changes).toEqual([COVER_ASKING, COVER_NO_ANSWER]);
    const again = asking(awayNumber());                               // a newer question on its way ...
    questionClosed();                                                 // ... its 10 seconds from now ...
    again();                                                          // ... answered: they end
    vi.advanceTimersByTime(10_000);
    expect(said()).toBe(COVER_ASKING);
    answered();
    uncover(awayNumber());
  });

  test("N2413: the code question over with no question on its way (the last one failed) - one is asked, as \"Try "
    + "again\" would; nothing asked and nothing said where no watch runs", () => {
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    noAnswer(awayNumber());
    questionClosed();
    expect(ask).toHaveBeenCalledTimes(1);
    expect(said()).toBe(COVER_ASKING);
    setAsker(null);
    noAnswer(awayNumber());
    questionClosed();
    expect(said()).toBe(COVER_NO_ANSWER);                             // no one to ask: "Try again" stays
    expect(tryAgain().hidden).toBe(false);
    uncover(awayNumber());
  });

  test("F59b-2: the code question over while the focus is on \"Try again\" (its dialog gave it back there) - the "
    + "button goes, so the focus goes to the heading; the place kept from before is the page's, given back at the "
    + "uncover (the portal's awayFocus)", () => {
    const button = aButton();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));                    // led nowhere: the page still runs
    noAnswer(awayNumber());                                            // "The server did not answer ..." - Try again
    tryAgain().focus();                                               // on it, then the code question's dialog,
    questionClosed();                                                 // ... answered: the button goes
    expect(tryAgain().hidden).toBe(true);
    expect(heading()).toHaveFocus();                                  // not a hidden button (a browser: the body)
    expect(uncover(awayNumber())).toBe(true);
    expect(button).toHaveFocus();                                     // the place read at the pagehide
  });

  test("a refusal under Block: the server's own sentence in its place", () => {
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    noAnswer(awayNumber(), "This network is outside the countries your organisation trusts.");
    expect(said()).toBe("This network is outside the countries your organisation trusts.");
    expect(tryAgain().hidden).toBe(false);
    uncover(awayNumber());
  });

  test("Try again with no question to ask loads the page fresh - covered until the page itself is replaced (F58-2)",
    () => {
      setAsker(null);
      showingAccount(true);
      const reload = vi.fn();
      vi.stubGlobal("location", { ...window.location, reload });
      window.dispatchEvent(page("pagehide", true));
      noAnswer(awayNumber());
      tryAgain().click();
      expect(reload).toHaveBeenCalledTimes(1);
      vi.unstubAllGlobals();
      expect(document.documentElement.hasAttribute("data-away")).toBe(true);
      expect(cover().hidden).toBe(false);
      uncover(awayNumber());
    });
});

describe("keys while covered (the review's change 6)", () => {
  test("reach only the cover and the code question - a hidden dialog's own keys never hear them", () => {
    const heard = vi.fn();
    document.addEventListener("keydown", heard, true);
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const key = (target, k) => target.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true }));
    key(document.body, "Escape");
    key(heading(), "Tab");
    expect(heard).not.toHaveBeenCalled();
    const box = document.createElement("div");
    box.className = "over-cover";
    const field = document.createElement("input");
    box.append(field);
    document.body.append(box);
    key(field, "Tab");
    expect(heard).toHaveBeenCalledTimes(1);
    uncover(awayNumber());
    key(document.body, "Escape");
    expect(heard).toHaveBeenCalledTimes(2);
    document.removeEventListener("keydown", heard, true);
  });

  test("N2404 (F58r-6): stopped at keydown, keyup and keypress; a hidden control's default cancelled, Tab's kept; the "
    + "body's kept (F5 and Ctrl+R reload); the cover's own button pressed by Enter and Space", () => {
    const types = ["keydown", "keyup", "keypress"];
    const heard = vi.fn();
    for (const type of types) document.addEventListener(type, heard, true);
    const button = aButton();                                        // a control that kept the focus, hidden now
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    // true: its default was cancelled
    const press = (target, type, init) => {
      const e = new KeyboardEvent(type, { bubbles: true, cancelable: true, ...init });
      target.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect(press(button, "keydown", { key: "Enter" })).toBe(true);    // never pressed ...
    expect(press(button, "keyup", { key: " " })).toBe(true);
    expect(press(button, "keypress", { key: "a" })).toBe(true);       // ... typed into or changed
    expect(press(button, "keydown", { key: "Tab" })).toBe(false);     // the browser moves the focus into what is shown
    expect(press(document.body, "keydown", { key: "F5" })).toBe(false);
    expect(press(document.body, "keydown", { key: "r", ctrlKey: true })).toBe(false);
    expect(press(document.documentElement, "keyup", { key: "F5" })).toBe(false);
    expect(press(tryAgain(), "keydown", { key: "Enter" })).toBe(false);
    expect(press(tryAgain(), "keyup", { key: " " })).toBe(false);
    expect(heard).not.toHaveBeenCalled();                            // no listener of the page heard one
    uncover(awayNumber());
    press(button, "keyup", { key: " " });
    expect(heard).toHaveBeenCalledTimes(1);
    for (const type of types) document.removeEventListener(type, heard, true);
  });
});

// B8b-LN2-2 (LX-4's way b, the manager's N2421): at a real return from the cache NVDA is sent nothing of the cover by
// itself - Chrome sends no focus event at a restore, and the heading has had the focus since the pagehide (N2416). So at
// a return the status line is emptied at once and its sentence written again 100 ms later: heard once (LX runs 9, 12,
// 13, 17). Not while the code question shows (said over it - run 14), not for a cover that went or was set again
// meanwhile, and not at a return whose pagehide wrote the cover's words - the first return of a page left for good,
// which NVDA reads by itself (runs 15, 18). Nothing else: no inert, no aria-hidden, no focus moved for it
describe("the cover's sentence at a return, once (B8b-LN2-2 - LX-4's way b)", () => {
  const status = () => cover().querySelector("[role=status]");

  test("a checking cover: the status emptied at once, its sentence written again 100 ms later - once; the focus on the "
    + "heading as before; asked at once", () => {
    vi.useFakeTimers();
    const ask = vi.fn();
    setAsker(ask);
    const button = aButton();
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([""]);
    expect(heading()).toHaveFocus();
    expect(ask).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(99);
    expect(written()).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(written()).toEqual([COVER_ASKING]);
    vi.advanceTimersByTime(10_000);
    expect(written()).toEqual([]);                                    // once
    expect(heading()).toHaveFocus();
    expect(uncover(awayNumber())).toBe(true);
    expect(button).toHaveFocus();
  });

  test("an answer within the 100 ms has taken the cover away: nothing is written after it (LX run 10 - the hidden line "
    + "holds the checking sentence again, written as the cover went)", () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(60);
    expect(uncover(awayNumber())).toBe(true);
    expect(written()).toEqual(["", COVER_ASKING]);
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([]);
    expect(said()).toBe(COVER_ASKING);
  });

  test("no answer within the 100 ms: the failure's sentence once, by the status, and nothing written after it (LX runs "
    + "12, 13); a page left for good whose sentence changes then (a sign-out's answer, N2418) - the same", () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(30);
    noAnswer(awayNumber());                                           // failed at once: the backend stopped
    expect(written()).toEqual(["", COVER_NO_ANSWER]);
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([]);
    expect(said()).toBe(COVER_NO_ANSWER);
    expect(tryAgain().hidden).toBe(false);
    uncover(awayNumber());
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true, left: LEFT_CODES });
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));                    // (its first return: nothing emptied)
    window.dispatchEvent(page("pageshow", true));                    // a return with no pagehide: emptied
    written();
    vi.advanceTimersByTime(50);
    leftSays(LEFT_CODES_IN);                                          // the codes' sign-out did not work
    expect(written()).toEqual([LEFT_CODES_IN]);
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([]);
    expect(said()).toBe(LEFT_CODES_IN);
    forget();
    pageLoadedAfresh();
  });

  test("the code question shows at the return: nothing emptied; shows by the 100 ms: nothing written over it (LX run "
    + "14) - when it is over, the sentence once, by the status", () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    let box = codeQuestion();
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([]);
    expect(said()).toBe(COVER_ASKING);
    box.remove();
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([""]);
    vi.advanceTimersByTime(50);
    box = codeQuestion();                                             // the server asks for the code meanwhile
    vi.advanceTimersByTime(50);
    expect(written()).toEqual([]);
    box.remove();
    questionClosed();                                                 // answered: the cover's sentence, once
    expect(written()).toEqual([COVER_ASKING]);
    uncover(awayNumber());
  });

  test("... and when it is over where no watch runs to ask, the sentence it held back is written all the same", () => {
    vi.useFakeTimers();
    setAsker(null);
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    const box = codeQuestion();
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([""]);
    box.remove();
    questionClosed();
    expect(written()).toEqual([COVER_ASKING]);
    uncover(awayNumber());
  });

  test("left again within the 100 ms (a new number): that return writes nothing more - the next return its own", () => {
    vi.useFakeTimers();
    setAsker(vi.fn());
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(50);
    window.dispatchEvent(page("pagehide", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([""]);
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([COVER_ASKING, ""]);                    // (in the return's own task: nothing heard)
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([COVER_ASKING]);
    uncover(awayNumber());
  });

  test("a page left for good: at the return whose pagehide wrote the cover's words - its first - nothing emptied, "
    + "nothing written (NVDA reads that cover by itself: LX runs 15, 18); at a return whose pagehide wrote nothing - "
    + "or with no pagehide - emptied, written again 100 ms later (run 16)", () => {
    vi.useFakeTimers();
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true, left: LEFT_LINK });
    window.dispatchEvent(page("pagehide", true));                    // "This page was left" written here
    const written = writesOf(status());
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([]);
    expect(said()).toBe(LEFT_LINK);
    window.dispatchEvent(page("pageshow", true));                    // a return with no pagehide: its words kept
    vi.advanceTimersByTime(100);
    expect(written()).toEqual(["", LEFT_LINK]);
    window.dispatchEvent(page("pagehide", true));                    // its screen still held: nothing written now
    window.dispatchEvent(page("pageshow", true));
    expect(written()).toEqual([""]);
    vi.advanceTimersByTime(100);
    expect(written()).toEqual([LEFT_LINK]);
    forget();                                                         // its screen gone: the pagehide does nothing
    const box = codeQuestion();                                       // not shown above this cover (F58r-2): no matter
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual(["", LEFT_LINK]);
    expect(heading()).toHaveTextContent(LEFT_TITLE);
    expect(heading()).toHaveFocus();
    box.remove();
    pageLoadedAfresh();
    const forget2 = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));                    // wrote the words - and led nowhere
    forget2();                                                        // its screen went meanwhile
    window.dispatchEvent(page("pagehide", true));                    // this leaving wrote nothing
    written();
    window.dispatchEvent(page("pageshow", true));
    vi.advanceTimersByTime(100);
    expect(written()).toEqual(["", LEFT_TEXT]);
    pageLoadedAfresh();
  });
});

// B8b-LN2-1 (the NVDA experiment's LX-4, the manager's N2421): NVDA keeps its copy of the page from before the leave and,
// at the first key under a cover that only hides the page, said the control that had the focus then; a focus inside a
// DIALOG is not taken for a return into that page. The cover's root is an alertdialog, modal, named by its heading and
// described by nothing (NVDA gives a dialog's description at every entry: the sentence would come twice) - set once, as
// it is built: it is hidden whenever the page is uncovered. It is no [role=dialog] - the history's refusal of moves
// under a dialog and the palette's Ctrl+K never meet it (change 13)
test("B8b-LN2-1: the cover is an alertdialog, modal, named by its heading, described by nothing; its section names "
  + "nothing, its heading is described by nothing; no [role=dialog] (change 13, R7)", () => {
  const root = cover();
  expect(root).toHaveAttribute("role", "alertdialog");
  expect(root).toHaveAttribute("aria-modal", "true");
  expect(root).toHaveAttribute("aria-labelledby", heading().id);
  expect(root).not.toHaveAttribute("aria-describedby");
  expect(root.querySelector("section")).not.toHaveAttribute("aria-labelledby");
  expect(heading()).not.toHaveAttribute("aria-describedby");
  expect(heading()).toHaveAttribute("tabindex", "-1");
  expect(root).toHaveTextContent("Phishing Risk Console");
  expect(screen.queryByRole("alertdialog")).toBeNull();               // hidden while the page is not covered
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  showingAccount(true);
  window.dispatchEvent(page("pagehide", true));
  expect(screen.getByRole("alertdialog", { name: COVER_TITLE })).toBe(root);
  expect(root).toHaveAccessibleDescription("");
  expect(screen.queryByRole("dialog")).toBeNull();                    // App's `[role="dialog"]` checks: not this one
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  expect(root.closest("[role=dialog]")).toBeNull();
  uncover(awayNumber());
  expect(root).toHaveAttribute("role", "alertdialog");                // set once: kept, hidden again
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

// G1b - the one-time secrets (the review's changes 4 and 5, N2306, N2310): a value shown only once is never shown again
// after a return from the cache - dropped at the RETURN, in the handler, before anything can uncover; never at a
// pagehide (one that led nowhere must not take the key from a person who only went to their app). A screen of a
// sign-in not finished, or a link's page, is covered for good: "Start again" loads the page fresh.
describe("one-time secrets (G1b)", () => {
  test("a signed-in screen's secret is dropped at the return, before the question is asked - not at pagehide", () => {
    const order = [];
    const forget = holdSecret(() => order.push("dropped"));
    setAsker(() => order.push("asked"));
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    expect(order).toEqual([]);
    window.dispatchEvent(page("pageshow", false));                    // not from the cache: nothing
    expect(order).toEqual([]);
    window.dispatchEvent(page("pageshow", true));
    expect(order).toEqual(["dropped", "asked"]);
    expect(heading()).toHaveTextContent(COVER_TITLE);
    expect(uncover(awayNumber())).toBe(true);                         // the rest: as R3
    forget();
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(order).toEqual(["dropped", "asked", "asked"]);             // let go: not dropped again
    uncover(awayNumber());
  });

  test("a sign-in not finished: covered at pagehide though no account is shown - this page was left, Start again; "
    + "its secret dropped at the return; never uncovered, nothing asked", () => {
    vi.useFakeTimers();
    const ask = vi.fn();
    setAsker(ask);
    showingAccount(false);
    const drop = vi.fn();
    const forget = holdSecret(drop, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    expect(isCovered()).toBe(true);
    expect(heading()).toHaveTextContent(LEFT_TITLE);
    expect(said()).toBe(LEFT_TEXT);
    expect(tryAgain().hidden).toBe(false);
    expect(tryAgain()).toHaveTextContent("Start again");
    vi.advanceTimersByTime(1000);
    expect(ask).not.toHaveBeenCalled();                               // nothing to ask: no session confirms it
    expect(drop).not.toHaveBeenCalled();
    window.dispatchEvent(page("pageshow", true));
    expect(drop).toHaveBeenCalledTimes(1);
    expect(ask).not.toHaveBeenCalled();
    expect(heading()).toHaveFocus();
    forget();
    showingAccount(true);                                             // the sign-in done underneath meanwhile
    expect(uncover(awayNumber())).toBe(false);
    screenReplaced();
    noAnswer(awayNumber());
    expect(isCovered()).toBe(true);
    expect(said()).toBe(LEFT_TEXT);
    const reload = vi.fn();
    vi.stubGlobal("location", { ...window.location, reload });
    tryAgain().click();                                               // Start again: the page loaded fresh ...
    expect(reload).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
    expect(document.documentElement.hasAttribute("data-away")).toBe(true);     // ... covered until it is (F58-2)
    expect(cover().hidden).toBe(false);
    expect(heading()).toHaveTextContent(LEFT_TITLE);
    pageLoadedAfresh();                                               // what the reload gives: the page's own cover
    expect(isCovered()).toBe(false);
    expect(heading()).toHaveTextContent(COVER_TITLE);
  });

  // F58r-1: the line that stands where a value was dropped must reach a person who cannot see it - at the uncover, the
  // focus that was lost or sat in what was dropped goes to that line (the first in the page's order), not to the view's
  // heading; a drop names its line by returning it (an element, or several)
  function line(text) {
    const p = document.createElement("p");
    p.tabIndex = -1;
    p.textContent = text;
    p.className = "test-line";
    document.body.append(p);
    return p;
  }
  afterEach(() => document.querySelectorAll(".test-line").forEach((p) => p.remove()));

  test("F58r-1: the focus sat in what was dropped - the line where the value was takes it at the uncover, the first "
    + "in the page's order", () => {
    const first = line("first");
    const second = line("second");
    const gone = aButton();                                          // in the part dropped at the return
    showingAccount(true);
    const forgetA = holdSecret(() => {
      gone.remove();
      return [second];
    });
    const forgetB = holdSecret(() => first);
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(heading()).toHaveFocus();
    expect(uncover(awayNumber())).toBe(true);
    expect(first).toHaveFocus();
    forgetA();
    forgetB();
  });

  test("F58r-1: no focus before the page was left either - the line takes it; N2407: a control still in the page had "
    + "it - the line all the same, whenever a value was dropped at this return; none dropped - back there", () => {
    const where = line("the line");
    document.activeElement?.blur?.();
    showingAccount(true);
    const forget = holdSecret(() => where);
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(uncover(awayNumber())).toBe(true);
    expect(where).toHaveFocus();
    const button = aButton();                                        // not dropped: still in the page (the rail's link)
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(uncover(awayNumber())).toBe(true);
    expect(where).toHaveFocus();                                      // the news of the return (B8-LA1-2)
    forget();
    button.focus();
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));                    // nothing held: nothing dropped
    expect(uncover(awayNumber())).toBe(true);
    expect(button).toHaveFocus();
  });

  test("N2407: unless the focus cannot go there - the open phone drawer holds the page behind it (inert): back where "
    + "it was, in the drawer", () => {
    const behind = document.createElement("div");
    behind.className = "test-line";
    document.body.append(behind);
    const where = document.createElement("p");
    where.tabIndex = -1;
    where.textContent = "the line";
    behind.append(where);
    const inDrawer = aButton();
    showingAccount(true);
    const forget = holdSecret(() => where);
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    behind.setAttribute("inert", "");                                 // App's drawer, open: the page behind held
    expect(uncover(awayNumber())).toBe(true);
    expect(inDrawer).toHaveFocus();
    forget();
  });

  test("F58r-1: the person put the focus into the page meanwhile - it stays there; a line no longer in the page - the "
    + "view's heading", () => {
    const where = line("the line");
    const gone = aButton();
    showingAccount(true);
    const forget = holdSecret(() => {
      gone.remove();
      return where;
    });
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    const field = document.createElement("input");
    field.className = "test-line";
    document.body.append(field);
    field.focus();                                                   // moved into the page meanwhile
    expect(uncover(awayNumber())).toBe(true);
    expect(field).toHaveFocus();
    forget();
    const view = document.createElement("main");
    view.className = "test-line";
    view.innerHTML = "<h1>Account</h1>";
    document.body.append(view);
    const gone2 = aButton();
    const forget2 = holdSecret(() => {
      gone2.remove();
      where.remove();
      return where;
    });
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(uncover(awayNumber())).toBe(true);
    expect(view.querySelector("h1")).toHaveFocus();
    forget2();
    // ... and beside it a line still in the page: that one, whatever came first
    const still = line("still here");
    const gone3 = aButton();
    const forget3 = holdSecret(() => {
      gone3.remove();
      const old = line("taken away");
      old.remove();
      return [old, still];
    });
    window.dispatchEvent(page("pagehide", true));
    window.dispatchEvent(page("pageshow", true));
    expect(uncover(awayNumber())).toBe(true);
    expect(still).toHaveFocus();
    forget3();
  });

  test("F58r-2: a page left for good is data-away=\"left\" - the code question is not shown above it (the sheet): the "
    + "focus stays on the cover's heading, its keys reach nothing; a checking cover is data-away=\"\"", () => {
    const heard = vi.fn();
    document.addEventListener("keydown", heard, true);
    const box = document.createElement("div");
    box.className = "over-cover";
    const field = document.createElement("input");
    box.append(field);
    document.body.append(box);
    showingAccount(true);
    window.dispatchEvent(page("pagehide", true));
    expect(document.documentElement.getAttribute("data-away")).toBe("");      // checking: the question shows
    uncover(awayNumber());
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    expect(document.documentElement.getAttribute("data-away")).toBe("left");
    window.dispatchEvent(page("pageshow", true));
    expect(document.documentElement.getAttribute("data-away")).toBe("left");
    expect(heading()).toHaveFocus();
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "1", bubbles: true, cancelable: true }));
    expect(heard).not.toHaveBeenCalled();
    document.removeEventListener("keydown", heard, true);
    forget();
    pageLoadedAfresh();
  });

  test("N2402 (F58r-8): the sentence of a page left for good is its kind's - given with the hold; the set-up's by "
    + "default; kept when that screen has gone by the return", () => {
    vi.useFakeTimers();
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true, left: LEFT_LINK });
    window.dispatchEvent(page("pagehide", true));
    expect(said()).toBe(LEFT_LINK);
    forget();                                                         // its screen gone meanwhile
    window.dispatchEvent(page("pageshow", true));
    expect(said()).toBe(LEFT_LINK);
    expect(heading()).toHaveTextContent(LEFT_TITLE);
    pageLoadedAfresh();
    const forget2 = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    expect(said()).toBe(LEFT_TEXT);
    forget2();
    pageLoadedAfresh();
    const forget3 = holdSecret(() => {}, { unfinished: true, left: LEFT_CODES });
    window.dispatchEvent(page("pageshow", true));                    // a page whose pagehide did not run
    vi.advanceTimersByTime(100);                                      // (its line written again - B8b-LN2-2)
    expect(said()).toBe(LEFT_CODES);
    forget3();
    pageLoadedAfresh();
  });

  test("a pagehide that led nowhere on a sign-in not finished: the cover stays (no question can confirm it)", () => {
    vi.useFakeTimers();
    showingAccount(false);
    const forget = holdSecret(() => {}, { unfinished: true });
    window.dispatchEvent(page("pagehide", true));
    vi.advanceTimersByTime(5000);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(isCovered()).toBe(true);
    forget();
    pageLoadedAfresh();
  });
});
