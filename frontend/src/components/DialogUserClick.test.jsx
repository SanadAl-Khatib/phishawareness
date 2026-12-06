// Phase 8, the review's F56c-1 (the front ends' code review of 6 Dec; the manager's message of 01:40) on A56b-6 (N1939):
// a click a PERSON makes is dispatched by the browser, which runs a microtask checkpoint after EACH of its listeners (HTML,
// "clean up after running script": the JavaScript stack is empty between two listeners) - so the microtasks the
// document's capture listener queues run before React's own listener, on the root, is even called. A click a SCRIPT
// dispatches (fireEvent, el.click(), dispatchEvent - every test here) keeps its caller on the stack: its microtasks wait
// for the whole dispatch. The note of the clicked control was let go two microtasks after the document's listener -
// before React heard a person's click in any browser, so a dialog a pointer opened on Safari or Firefox for macOS still
// closed onto the view's name, while every test passed. It is now kept until the page's next task.
// jsdom CANNOT run a checkpoint between two listeners of one dispatch. These tests stand in for it: the click's handler
// draws the dialog only after the microtasks queued at the document's listener have run - as React's listener comes
// after them for a person's click - and as synchronously as React draws after its listener (flushSync in a microtask).
// The browser walk that shows the real thing (A56b-6's steps, never looked at in this phase): Safari on a Mac (without
// "Press Tab to highlight each item") and an iPhone, Firefox on macOS - People, open a person 40 rows down by a click,
// Escape: the focus on that person's name, not on the heading at the top.
import React, { useState } from "react";
import { flushSync } from "react-dom";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import Dialog from "./Dialog.jsx";

// `then` runs after `n` microtasks, each queued by the one before - all of them before the page's next task
function afterMicrotasks(n, then) {
  queueMicrotask(() => (n > 1 ? afterMicrotasks(n - 1, then) : then()));
}

// "Open" opens the dialog as React would after a person's click: once the microtasks queued at the document's
// listener have run (eight hops - a note let go after any fewer microtasks is let go too soon), synchronously
function Page() {
  const [open, setOpen] = useState(false);
  return (
    <main tabIndex={-1}>{/* as the shell's (F57-1) */}
      <h1 tabIndex={-1}>People</h1>
      <button type="button" onClick={() => afterMicrotasks(8, () => flushSync(() => setOpen(true)))}>Open</button>
      {open && (
        <Dialog title="Forget this device?" describedBy="what" onCancel={() => setOpen(false)}>
          <p id="what">It is asked for the code again.</p>
          <button type="button">Forget</button>
        </Dialog>
      )}
    </main>
  );
}
const opener = () => screen.getByRole("button", { name: "Open" });
const heading = () => screen.getByRole("heading", { name: "People" });
const escape = () => fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
// a click with no focus given to its button (Safari's, Firefox's on macOS), the drawing left to React's own timing
const click = (el) => el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));

let actEnvironment;
beforeEach(() => { actEnvironment = globalThis.IS_REACT_ACT_ENVIRONMENT; });
afterEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = actEnvironment; });

describe("the clicked control is kept past the microtasks a person's click runs before React hears it (F56c-1)", () => {
  test("drawn after the microtasks of the document's listener (a browser: before React's listener): closed with "
    + "Escape, the focus is on the button - not the view's name", async () => {
    render(<Page />);
    act(() => { screen.getByRole("main").focus(); });   // the press focused `main`, not the button (F57-1's engines)
    globalThis.IS_REACT_ACT_ENVIRONMENT = false;          // no act(): the drawing comes when the page's work lets it
    click(opener());
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    globalThis.IS_REACT_ACT_ENVIRONMENT = actEnvironment;
    escape();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(opener()).toHaveFocus();
    expect(heading()).not.toHaveFocus();
  });
  // Let go at the page's next task: DialogPointerBack.test.jsx's "a dialog drawn after the click's own turn (here a
  // timer)" and "a dialog a key opens afterwards" hold it.
});
