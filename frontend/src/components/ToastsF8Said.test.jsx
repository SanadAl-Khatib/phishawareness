// Phase 8, the small re-review's A56-7 (the accessibility review's A-7, LOW) with the manager's N1715: F8 takes the focus
// to the newest toast's Dismiss when no Undo is shown (A-4), and that button says so (`aria-keyshortcuts`) - but the
// attribute is read only once a person is ON the button, when F8 no longer helps: a toast without Undo was said as its
// words alone, so F8 was found by nobody who cannot see the stack. Now the first toast without Undo on a view's stack,
// while no Undo is shown, is said with "Press F8 to reach Dismiss." after its words - once per view, so the sentences
// stay short; an Undo's toast still says "Press F8 to reach Undo." (F5b). It is judged once, when the toast comes: an
// older toast is never said again for it. The polite region is read as a screen reader hears it (Announce puts the
// words in FIRST_SAY_MS after it is drawn).
import React from "react";
import { act, fireEvent, render, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { toasts } from "../notify.js";
import { FIRST_SAY_MS } from "./Announce.jsx";
import Toasts from "./Toasts.jsx";

const drawn = () => render(<main><h1 tabIndex={-1}>People</h1><Toasts /></main>);
async function heard() {
  await act(async () => { await new Promise((resolve) => { setTimeout(resolve, FIRST_SAY_MS + 60); }); });
  return document.querySelector(".toasts-said").textContent;
}
const stack = () => within(document.querySelector(".toasts"));

describe("F8 to a toast's Dismiss is said before it is needed - once per view (A56-7)", () => {
  test("the first toast without Undo on a view's stack: its words, then how to reach its Dismiss", async () => {
    drawn();
    act(() => { toasts.exported(1); });
    expect(await heard()).toBe("Exported 1 selected person. Press F8 to reach Dismiss.");
  });

  test("... once: the next one on that stack is said with its words only", async () => {
    drawn();
    act(() => { toasts.exported(1); });
    await heard();
    act(() => { toasts.exported(2); });
    expect(await heard()).toBe("Exported 2 selected people.");
  });

  test("an Undo shown - F8 goes to it: a toast without Undo says nothing of a Dismiss, and the words wait for one "
    + "that comes with no Undo shown", async () => {
    drawn();
    act(() => { toasts.filtersCleared(() => {}); });
    expect(await heard()).toBe("Filters cleared. Press F8 to reach Undo.");
    act(() => { toasts.exported(1); });
    expect(await heard()).toBe("Exported 1 selected person.");
    // the Undo used: F8 now reaches the export's Dismiss - but that older toast is not said again for it
    fireEvent.click(stack().getByRole("button", { name: "Undo" }));
    expect(await heard()).toBe("Exported 1 selected person.");
    act(() => { toasts.exported(2); });
    expect(await heard()).toBe("Exported 2 selected people. Press F8 to reach Dismiss.");
  });

  test("two toasts in one go: the one that is said - the newer - carries the words", async () => {
    drawn();
    act(() => { toasts.exported(1); toasts.exported(2); });
    expect(await heard()).toBe("Exported 2 selected people. Press F8 to reach Dismiss.");
  });

  test("another view's stack, drawn anew: said there once again", async () => {
    const { unmount } = drawn();
    act(() => { toasts.exported(1); });
    await heard();
    unmount();
    drawn();
    act(() => { toasts.exported(2); });
    expect(await heard()).toBe("Exported 2 selected people. Press F8 to reach Dismiss.");
  });
});
