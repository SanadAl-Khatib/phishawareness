// Phase 8, the review's A56b-6 (the accessibility review; the WAI-ARIA dialog pattern; C14's call N1939): Safari on a Mac
// and an iPhone, and Firefox on macOS, give a clicked or tapped button no focus. A dialog keeps where the focus was when
// it opened and gives it back there when it closes - so every dialog a pointer opened there saw the page body, and
// A56-9 sends the body's focus to the view's name: Search, a person's drawer, Mark reviewed, Forget, Reset two-step
// closed onto the heading at the top, the person's place (a row 40 rows down) lost. Now a click is heard first and
// kept for its own turn of the page's work: a dialog drawn in that turn - by the click's own handler - takes the control
// clicked as where the focus was. One drawn later (a request's answer, a timer, a key pressed afterwards) takes nothing
// from it: the view's name, as A56-9 says. jsdom gives a fireEvent click no focus - Safari's way.
import React, { useState } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import Dialog from "./Dialog.jsx";

// "Open" opens the dialog in its own click - or, `later`, a moment after it; the key "o" on the page opens it too
function Page({ later = false }) {
  const [open, setOpen] = useState(false);
  const opens = () => (later ? setTimeout(() => setOpen(true), 0) : setOpen(true));
  // `tabIndex` as the shell's (F57-1); a press that focused `main` first is DialogClickInFocusable.test.jsx's - here the
  // focus is cleared to the body (an opener with no focusable ancestor: the top bar, the rail)
  return (
    <main tabIndex={-1} onKeyDown={(e) => { if (e.key === "o") setOpen(true); }}>
      <h1 tabIndex={-1}>People</h1>
      <button type="button" onClick={opens}><span>Open</span></button>
      <button type="button">Elsewhere</button>
      {open && (
        <Dialog title="Forget this device?" describedBy="what" onCancel={() => setOpen(false)}>
          <p id="what">It is asked for the code again.</p>
          <button type="button">Forget</button>
          <button type="button" onClick={() => setOpen(false)}>Cancel</button>
        </Dialog>
      )}
    </main>
  );
}
const opener = () => screen.getByRole("button", { name: "Open" });
const heading = () => screen.getByRole("heading", { name: "People" });
const nothingFocused = () => act(() => { document.activeElement?.blur(); });
const escape = () => fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

describe("a dialog a pointer opened gives the focus back to what was clicked - also where the click gave it none "
  + "(A56b-6)", () => {
  test("Safari's click (no focus on the button): closed with Escape, the focus is on the button - not the view's name",
    () => {
      render(<Page />);
      nothingFocused();
      fireEvent.click(opener());
      expect(screen.getByRole("button", { name: "Forget" })).toHaveFocus();
      escape();
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(opener()).toHaveFocus();
    });

  test("... closed by its own Cancel - and a click on the words inside the button counts as the button", () => {
    render(<Page />);
    nothingFocused();
    fireEvent.click(screen.getByText("Open"));                      // the span: the button is its nearest control
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(opener()).toHaveFocus();
  });

  test("a dialog drawn after the click's own turn (here a timer) takes nothing from it: the view's name, as A56-9 "
    + "says", async () => {
    render(<Page later />);
    nothingFocused();
    fireEvent.click(opener());
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    escape();
    expect(heading()).toHaveFocus();
  });

  // (F56c-1: this is a SCRIPT's click - its microtasks wait for the whole dispatch; a person's click runs them before
  // React hears it, which jsdom cannot do: DialogUserClick.test.jsx stands in for that)
  test("a script's click outside act(): React draws what it opened in a microtask after the click - the control is "
    + "still kept then", async () => {
      const actEnvironment = globalThis.IS_REACT_ACT_ENVIRONMENT;
      render(<Page />);
      nothingFocused();
      globalThis.IS_REACT_ACT_ENVIRONMENT = false;          // no act(): React schedules its drawing in its microtask
      try {
        opener().dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
        expect(screen.queryByRole("dialog")).toBeNull();     // not drawn yet: the microtask comes after the click
        await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
      } finally {
        globalThis.IS_REACT_ACT_ENVIRONMENT = actEnvironment;
      }
      escape();
      expect(opener()).toHaveFocus();
    });

  test("a click is kept for its own turn only: a dialog a key opens afterwards does not go back to it", async () => {
    render(<Page />);
    nothingFocused();
    fireEvent.click(screen.getByRole("button", { name: "Elsewhere" }));     // opens nothing; Safari: no focus
    await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 0); }); });
    fireEvent.keyDown(heading(), { key: "o" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    escape();
    expect(heading()).toHaveFocus();
  });

  test("where the browser gave the focus to a control (Chrome, Edge - or the keyboard), as before: back there", () => {
    render(<Page />);
    act(() => { screen.getByRole("button", { name: "Elsewhere" }).focus(); });
    fireEvent.click(opener());
    escape();
    expect(screen.getByRole("button", { name: "Elsewhere" })).toHaveFocus();
  });
});
