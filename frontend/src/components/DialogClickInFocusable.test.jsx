// Phase 8, the confirming review's F57-1 (the front ends' code review of 6 Dec, MEDIUM; the manager's call N2103; my call
// N2180) on F56c-1 / A56b-6 (N1939, N1945): Safari on a Mac and an iPhone, and Firefox on macOS, give a clicked button no
// focus - but they do not leave the focus on the page body either: the mouse press focuses the button's NEAREST
// FOCUSABLE ANCESTOR (WebKit's EventHandler, Gecko's EventStateManager); only where there is none is the focus cleared
// to the body. Every view of the console is inside <main tabIndex={-1}> (App.jsx), a table inside a ScrollBox (tabIndex
// 0), a dialog's controls inside its box (tabIndex -1): the click's control was taken only for openers with no such
// ancestor (the top bar, the rail) - a person's drawer, Forget, Mark reviewed, Reset two-step, a dialog opened from
// another closed onto `main`, the table's box or the first dialog's box, the person's place lost. Now the click's
// control is where the focus was also when the focus sits on an ANCESTOR of it (the body is one; Chrome's focused button
// contains itself). jsdom gives a fireEvent click no focus: `press` does first what those engines do. NOT PROVABLE HERE:
// the engines themselves - no Safari, no Firefox on macOS on this PC (the browser look's Q1).
import React, { useState } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import Dialog from "./Dialog.jsx";
import ScrollBox from "./ScrollBox.jsx";

// a mouse's press as Safari and Firefox on macOS make it: the focus to the button's nearest focusable ancestor (never
// the button itself), else cleared to the page body - then the click
function press(el) {
  const host = el.parentElement?.closest("[tabindex]");
  act(() => { if (host) host.focus(); else document.activeElement?.blur(); });
  fireEvent.click(el);
}
const top = () => screen.getAllByRole("dialog").at(-1);
const escape = () => fireEvent.keyDown(top(), { key: "Escape" });
const button = (name) => screen.getByRole("button", { name });

// the shell as it is: the view in <main tabIndex={-1}>, a table in a ScrollBox; the person's dialog opens a second one
function Page() {
  const [person, setPerson] = useState(false);
  const [reset, setReset] = useState(false);
  return (
    <main id="main-content" tabIndex={-1}>
      <h1 tabIndex={-1}>People</h1>
      <button type="button" onClick={() => setPerson(true)}>Search</button>
      <ScrollBox label="People">
        <table><tbody><tr><td>
          <button type="button" onClick={() => setPerson(true)}>Ada Lovelace</button>
        </td></tr></tbody></table>
      </ScrollBox>
      {person && (
        <Dialog title="Ada Lovelace" describedBy="who" onCancel={() => setPerson(false)}>
          <p id="who">Marketing.</p>
          <button type="button" onClick={() => setReset(true)}>Reset two-step</button>
          <button type="button" onClick={() => setPerson(false)}>Close</button>
        </Dialog>
      )}
      {reset && (
        <Dialog title="Reset two-step?" describedBy="what" onCancel={() => setReset(false)}>
          <p id="what">They set it up again at their next sign-in.</p>
          <button type="button" onClick={() => setReset(false)}>Cancel</button>
        </Dialog>
      )}
    </main>
  );
}

describe("a dialog a pointer opened goes back to what was clicked where the press focused an ancestor of it - "
  + "<main>, a table's box, the first dialog's box (F57-1)", () => {
  test("a button in the view - the press focused <main>: closed with Escape, the focus is on the button, not <main>",
    () => {
      render(<Page />);
      press(button("Search"));
      expect(top()).toHaveAccessibleName("Ada Lovelace");
      escape();
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(button("Search")).toHaveFocus();
    });

  test("a name in a table - the press focused its ScrollBox: closed by its own Close, the focus is on the name, not "
    + "the table's box", () => {
    render(<Page />);
    press(button("Ada Lovelace"));
    fireEvent.click(button("Close"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button("Ada Lovelace")).toHaveFocus();
    expect(screen.getByRole("region", { name: "People" })).not.toHaveFocus();
  });

  test("a button in an open dialog that opens a second - the press focused the first dialog's box: the second closed, "
    + "the focus is on that button; the first closed, on the name", () => {
    render(<Page />);
    press(button("Ada Lovelace"));
    press(button("Reset two-step"));
    expect(top()).toHaveAccessibleName("Reset two-step?");
    escape();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(button("Reset two-step")).toHaveFocus();
    escape();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button("Ada Lovelace")).toHaveFocus();
  });

  test("Chrome's press (the button itself takes the focus): back on the button, as before", () => {
    render(<Page />);
    act(() => { button("Search").focus(); });
    fireEvent.click(button("Search"));
    escape();
    expect(button("Search")).toHaveFocus();
  });
});
