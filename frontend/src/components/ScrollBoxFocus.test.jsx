// Phase 8, the seventh browser look's B7-1 (low): at 360 px in Manage > Campaigns, Tab left a focused "Status of ..."
// select mostly outside its table's scroll box - 11 of its 92 px in sight - because a browser does not scroll a
// control that is partly in view, and nothing of the box did. Now a control that takes the focus BY THE KEYBOARD
// inside a scroll box is brought wholly into the box's sight, its focus ring (4 px) with it - the box alone scrolls,
// never the page; a pointer's press moves nothing. jsdom has no layout: the rectangles are given here, as a browser
// would measure them (the box at x 17-343, its client area 326 px; the content 670 px wide).
// F58r-3 (low), then the eighth look's B8-LA1-1: decided by the PRESS - not by a 0 ms timer after `pointerdown` (a
// tap's focus comes when the finger lifts, long after it) and not by `:focus-visible` (Chrome 158 counts a <select>
// focused by the mouse as focus-visible, so a click on a half-seen select scrolled the box under the pointer). A focus
// that comes while a pointer's press is on its way - from its pointerdown until its click, its pointercancel, or a
// short moment after its pointerup with no click - moves nothing; a key ends the press at once; any other focus is the
// keyboard's or a script's and is brought into sight. Chrome's own signal is modelled below (jsdom matches
// `:focus-visible` as `:focus`) - the rule no longer asks it; it shows why the old one failed.
import React from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import ScrollBox from "./ScrollBox.jsx";

let lastInput = "key";
const byKey = () => { lastInput = "key"; };
const byPointer = () => { lastInput = "pointer"; };
beforeEach(() => {
  lastInput = "key";
  document.addEventListener("keydown", byKey, true);
  document.addEventListener("pointerdown", byPointer, true);
  const matches = Element.prototype.matches;
  vi.spyOn(Element.prototype, "matches").mockImplementation(function focusVisible(selector) {
    if (selector !== ":focus-visible") return matches.call(this, selector);
    return this === document.activeElement
      && (lastInput === "key" || matches.call(this, "input:not([type=checkbox]):not([type=radio]), textarea, select"));
  });
});
afterEach(() => {
  document.removeEventListener("keydown", byKey, true);
  document.removeEventListener("pointerdown", byPointer, true);
});

const BOX = { left: 17, width: 326 };
let scrolled = 0;                                      // the box's scrollLeft
function laidOut(places) {
  render(
    <main>
      <button type="button">Before</button>
      <ScrollBox label="Campaigns">
        {Object.keys(places).map((name) => <button key={name} type="button">{name}</button>)}
      </ScrollBox>
    </main>);
  const box = screen.getByRole("region", { name: "Campaigns" });
  scrolled = 0;
  const sets = vi.fn();
  Object.defineProperty(box, "scrollLeft", { configurable: true, get: () => scrolled,
                                             set: (v) => { sets(v); scrolled = v; } });
  Object.defineProperty(box, "clientWidth", { configurable: true, get: () => BOX.width });
  Object.defineProperty(box, "clientLeft", { configurable: true, get: () => 0 });
  box.getBoundingClientRect = () => new DOMRect(BOX.left, 100, BOX.width, 400);
  for (const [name, [x, w]] of Object.entries(places)) {
    // where the control is drawn now: its place in the content less what the box has scrolled
    screen.getByRole("button", { name }).getBoundingClientRect = () => new DOMRect(BOX.left + x - scrolled, 120, w, 30);
  }
  const page = vi.spyOn(window, "scrollTo");
  return { box, sets, page };
}
afterEach(() => vi.restoreAllMocks());
// Tab from the page: "Before", the box (a region the keyboard reaches), then the control in it
async function tabToControl(user = userEvent.setup()) {
  for (let i = 0; i < 3; i += 1) await user.tab();
  return user;
}

describe("a control focused by the keyboard in a scroll box is brought wholly into the box's sight (B7-1)", () => {
  test("cut at the box's right edge: the box scrolls just enough - its end and its ring in sight", async () => {
    const { sets, page } = laidOut({ "Status of Credential Harvest": [263, 92] });   // x 280-372: 29 px past 343
    await tabToControl();
    expect(screen.getByRole("button", { name: "Status of Credential Harvest" })).toHaveFocus();
    expect(scrolled).toBe(263 + 92 + 4 - BOX.width);                     // 33: the end at the box's end, the ring too
    expect(sets).toHaveBeenCalledTimes(1);
    expect(page).not.toHaveBeenCalled();                                  // the page never jumps
  });

  test("cut at the box's left edge (scrolled past it): the box scrolls back - its start and its ring in sight",
    async () => {
      const { box } = laidOut({ "Status of Link Only": [280, 92] });
      scrolled = 344;                                                     // x -64..28: 11 of 92 px in the box
      await tabToControl();
      expect(scrolled).toBe(280 - 4);                                     // its start, and its ring, at the box's start
      expect(box.scrollLeft).toBe(276);
    });

  test("wholly in sight already: nothing moves", async () => {
    const { sets } = laidOut({ "Status of Phish": [40, 92] });
    await tabToControl();
    expect(sets).not.toHaveBeenCalled();
  });

  test("wider than the box: its start in sight", async () => {
    const { sets } = laidOut({ "A wide control": [500, 400] });
    await tabToControl();
    expect(sets).toHaveBeenCalledWith(500 - 4);
  });

  test("a pointer's press moves nothing - the box stays where it was", async () => {
    const { sets } = laidOut({ "Status of Credential Harvest": [263, 92] });
    await userEvent.setup().click(screen.getByRole("button", { name: "Status of Credential Harvest" }));
    expect(screen.getByRole("button", { name: "Status of Credential Harvest" })).toHaveFocus();
    expect(sets).not.toHaveBeenCalled();
  });

  test("after a pointer's press, the next control the keyboard reaches is brought into sight again", async () => {
    const { sets } = laidOut({ "Status of Phish": [40, 92], "Status of Credential Harvest": [263, 92] });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Status of Phish" }));
    expect(sets).not.toHaveBeenCalled();
    await user.tab();
    expect(screen.getByRole("button", { name: "Status of Credential Harvest" })).toHaveFocus();
    expect(scrolled).toBe(263 + 92 + 4 - BOX.width);
  });

  test("F58r-3: a finger's tap - its focus comes after the finger lifts (between its pointerup and its click), long "
    + "after the press began: nothing moves", async () => {
    const { sets } = laidOut({ "Status of Credential Harvest": [263, 92] });
    const control = screen.getByRole("button", { name: "Status of Credential Harvest" });
    fireEvent.pointerDown(control, { pointerType: "touch" });
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 30); }); });
    fireEvent.pointerUp(control, { pointerType: "touch" });              // the finger lifts ...
    act(() => control.focus());                                          // ... the focus of the tap's mousedown ...
    fireEvent.click(control);                                            // ... then its click
    expect(control).toHaveFocus();
    expect(sets).not.toHaveBeenCalled();
  });

  test("B8-LA1-1: a MOUSE click on a select half in the box - Chrome counts its focus as focus-visible: nothing moves",
    async () => {
      render(<main><ScrollBox label="Campaigns"><select aria-label="Status of Credential Harvest">
        <option>completed</option></select></ScrollBox></main>);
      const box = screen.getByRole("region", { name: "Campaigns" });
      const sets = vi.fn();
      Object.defineProperty(box, "scrollLeft", { configurable: true, get: () => 7, set: sets });
      Object.defineProperty(box, "clientWidth", { configurable: true, get: () => BOX.width });
      Object.defineProperty(box, "clientLeft", { configurable: true, get: () => 0 });
      box.getBoundingClientRect = () => new DOMRect(BOX.left, 100, BOX.width, 400);
      const select = screen.getByRole("combobox", { name: "Status of Credential Harvest" });
      select.getBoundingClientRect = () => new DOMRect(BOX.left + 270 - 7, 120, 92, 30);   // 60 % in sight
      await userEvent.setup().click(select);
      expect(select).toHaveFocus();
      expect(select.matches(":focus-visible")).toBe(true);              // Chrome's signal says "keyboard" ...
      expect(sets).not.toHaveBeenCalled();                               // ... the press says otherwise
    });

  test("a press that ends in no click is over a short moment after its pointerup; a key ends one at once; so does "
    + "its pointercancel - a script's focus then is brought into sight", async () => {
    const { sets } = laidOut({ "Status of Credential Harvest": [263, 92], "Status of Phish": [40, 92] });
    const far = screen.getByRole("button", { name: "Status of Credential Harvest" });
    const near = screen.getByRole("button", { name: "Status of Phish" });
    fireEvent.pointerDown(near, { pointerType: "mouse" });
    fireEvent.pointerUp(near, { pointerType: "mouse" });
    fireEvent.click(near);                                               // the press is over at its click ...
    act(() => far.focus());                                              // ... a script's focus after it: into sight
    expect(sets).toHaveBeenCalledTimes(1);
    act(() => near.focus());
    scrolled = 0;
    sets.mockClear();
    fireEvent.pointerDown(near, { pointerType: "mouse" });
    fireEvent.pointerUp(near, { pointerType: "mouse" });               // no click: moved off before it ended
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 400); }); });
    act(() => far.focus());
    expect(sets).toHaveBeenCalledTimes(1);
    act(() => near.focus());
    scrolled = 0;
    fireEvent.pointerDown(near, { pointerType: "mouse" });
    fireEvent.keyDown(document.body, { key: "Tab" });
    act(() => far.focus());
    expect(sets).toHaveBeenCalledTimes(2);
    act(() => near.focus());
    scrolled = 0;
    fireEvent.pointerDown(near, { pointerType: "touch" });
    fireEvent.pointerCancel(near, { pointerType: "touch" });           // a scroll of the page took the finger
    act(() => far.focus());
    expect(sets).toHaveBeenCalledTimes(3);
  });

  test("a script's focus after a key (a key that moves the focus): brought into sight - B7-1's cure kept", () => {
    const { sets } = laidOut({ "Status of Credential Harvest": [263, 92] });
    fireEvent.keyDown(document.body, { key: "ArrowDown" });
    act(() => screen.getByRole("button", { name: "Status of Credential Harvest" }).focus());
    expect(scrolled).toBe(263 + 92 + 4 - BOX.width);
    expect(sets).toHaveBeenCalledTimes(1);
  });

  test("the box itself focused: nothing moves", async () => {
    const { box, sets } = laidOut({ "Status of Credential Harvest": [263, 92] });
    const user = await tabToControl();
    await user.tab({ shift: true });
    expect(box).toHaveFocus();
    expect(sets).toHaveBeenCalledTimes(1);                                // the control's move only
  });
});
