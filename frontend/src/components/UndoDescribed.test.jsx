// Phase 8's fix round, A-13: an Undo toast has no clock and sits at the end of the Tab order - reached later by Tab or
// by F8, a screen reader said "Undo, button" and never what it undoes. Undo is described by its own toast's words
// ("Filters cleared."), as Dismiss is named by them.
import React from "react";
import { act, render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { toasts } from "../notify.js";
import Toasts from "./Toasts.jsx";

describe("Undo says what it undoes (A-13)", () => {
  test("described by its toast's words", () => {
    render(<main><Toasts /></main>);
    act(() => { toasts.filtersCleared(() => {}); });
    const undo = screen.getByRole("button", { name: "Undo" });
    expect(undo).toHaveAccessibleDescription("Filters cleared.");
    expect(screen.getByRole("button", { name: "Dismiss: Filters cleared." })).toBeInTheDocument();
  });

  test("each Undo by its own toast's words", () => {
    render(<main><Toasts /></main>);
    act(() => { toasts.filtersCleared(() => {}); });
    act(() => { toasts.selectionCleared(() => {}); });
    const shown = [...document.querySelectorAll(".toast")];
    expect(shown.length).toBeGreaterThan(0);
    for (const toast of shown) {
      const undo = toast.querySelector(".toast-undo");
      expect(undo).toHaveAccessibleDescription(toast.firstChild.textContent);
    }
  });
});
