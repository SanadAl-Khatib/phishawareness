// The picker's Enter leaves an input method's Enter alone (Phase 7b, review FX69; as the portal page's picker -
// agent D's N592). FX40 holds Enter in the country search, so it never submits the form. But the Enter that ends
// an input method's composition (a name typed through an IME: `isComposing`) is the IME's own key - it puts the
// word in the field and submits nothing - so the picker lets it be. fireEvent's keydown says whether the key was
// held (false) or left to the browser (true).
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import CountryPicker from "./CountryPicker.jsx";

function inAForm() {
  const sent = vi.fn((e) => e.preventDefault());
  render(<form onSubmit={sent}><CountryPicker legend="Countries" chosen={[]} onChange={() => {}} /><button>Save</button></form>);
  return screen.getByLabelText("Find a country by name or code");
}

test("the Enter that ends a composition is the IME's: not held", () => {
  const search = inAForm();
  expect(fireEvent.keyDown(search, { key: "Enter", isComposing: true })).toBe(true);
});

test("any other Enter in the search is held, as FX40 holds it", () => {
  const search = inAForm();
  expect(fireEvent.keyDown(search, { key: "Enter" })).toBe(false);
  expect(fireEvent.keyDown(search, { key: "Enter", isComposing: false })).toBe(false);
  expect(fireEvent.keyDown(search, { key: "a", isComposing: true })).toBe(true);     // other keys: never held
});
