// A group of radio buttons is ONE stop of the console dialog's Tab ring (Phase 7b, review FX39 - A4; N456). The
// browser's own Tab order keeps only a group's checked radio (its first while none is checked; the arrow keys
// move inside the group). So Tab from the last stop comes back to the CHECKED radio - not to an unchecked one,
// where Space would switch the choice - and Shift+Tab from the checked radio wraps to the last stop instead of
// leaving the dialog (the rest of the shell is inert: the focus would go to the browser's own controls).
// fireEvent's keydown says whether the dialog took the key over (false) or left it to the browser (true); the
// real "Allow until" is driven with user-event's Tab, which keeps a radio group as browsers do.
import React, { useState } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import Dialog from "./Dialog.jsx";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";

// A dialog with a group of three radios (`start`: the one checked, null: none), a field and two buttons - the
// group first, or (`groupLast`) after the buttons.
function Page({ start, groupLast = false }) {
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState(start);
  const radio = (value) => (
    <label key={value}>
      <input type="radio" name="scope" value={value} checked={scope === value} onChange={() => setScope(value)} />
      {` ${value}`}
    </label>
  );
  const group = <fieldset><legend>From</legend>{["these", "chosen", "any"].map(radio)}</fieldset>;
  return (
    <div className="shell">
      <main><button onClick={() => setOpen(true)}>Open</button></main>
      {open && (
        <Dialog title="Allow?" onCancel={() => setOpen(false)}>
          {!groupLast && group}
          <input aria-label="Code" />
          <button>Allow</button>
          <button>Cancel</button>
          {groupLast && group}
        </Dialog>
      )}
    </div>
  );
}
async function opened(props) {
  const user = userEvent.setup();
  render(<Page {...props} />);
  await user.click(screen.getByRole("button", { name: "Open" }));
  return screen.getByRole("dialog");
}
const radio = (name) => screen.getByRole("radio", { name });
const button = (name) => screen.getByRole("button", { name });
const tab = (dialog, shift = false) => fireEvent.keyDown(dialog, { key: "Tab", shiftKey: shift });

describe("a group of radios is one stop: its checked radio", () => {
  test.each(["chosen", "any"])("Tab from the last stop comes back to the checked radio (%s) - not the group's first",
    async (checked) => {
      const dialog = await opened({ start: checked });
      button("Cancel").focus();
      expect(tab(dialog)).toBe(false);                 // taken over: the ring's own move
      expect(radio(checked)).toHaveFocus();
    });

  test.each(["chosen", "any"])("Shift+Tab from the checked radio (%s) wraps to the last stop - it never leaves the "
    + "dialog", async (checked) => {
    const dialog = await opened({ start: checked });
    radio(checked).focus();
    expect(tab(dialog, true)).toBe(false);
    expect(button("Cancel")).toHaveFocus();
  });

  test("the first radio checked: the same ring as before", async () => {
    const dialog = await opened({ start: "these" });
    button("Cancel").focus();
    expect(tab(dialog)).toBe(false);
    expect(radio("these")).toHaveFocus();
    expect(tab(dialog, true)).toBe(false);
    expect(button("Cancel")).toHaveFocus();
  });

  test("none checked: the group's first radio is its stop", async () => {
    const dialog = await opened({ start: null });
    button("Cancel").focus();
    expect(tab(dialog)).toBe(false);
    expect(radio("these")).toHaveFocus();
    expect(tab(dialog, true)).toBe(false);
    expect(button("Cancel")).toHaveFocus();
  });

  test("the group as the last stop: Tab from its checked radio wraps to the first stop; Shift+Tab from the first "
       + "stop comes back to the checked radio", async () => {
    const dialog = await opened({ start: "chosen", groupLast: true });
    radio("chosen").focus();
    expect(tab(dialog)).toBe(false);
    expect(screen.getByLabelText("Code")).toHaveFocus();
    expect(tab(dialog, true)).toBe(false);
    expect(radio("chosen")).toHaveFocus();
  });

  test("none checked, the focus on the group's LAST radio (where Shift+Tab into such a group lands): the group is "
       + "still one stop - Shift+Tab wraps", async () => {
    const dialog = await opened({ start: null });
    radio("any").focus();
    expect(tab(dialog, true)).toBe(false);
    expect(button("Cancel")).toHaveFocus();
  });

  test("a group is one name in one form: the same name in another form is another group", async () => {
    function TwoForms() {
      const pick = (value, on) => (
        <label><input type="radio" name="pick" value={value} defaultChecked={on} />{` ${value}`}</label>);
      return (
        <Dialog title="Two groups" onCancel={() => {}}>
          <form>{pick("a1")}{pick("a2", true)}</form>
          <button>One</button>
          <form>{pick("b1")}{pick("b2", true)}</form>
        </Dialog>
      );
    }
    render(<TwoForms />);
    const dialog = screen.getByRole("dialog");
    radio("b2").focus();
    expect(tab(dialog)).toBe(false);                    // b2 is the last stop: around to the first, a2
    expect(radio("a2")).toHaveFocus();
  });

  test("radios with no name are each a stop of their own", async () => {
    render(
      <Dialog title="No names" onCancel={() => {}}>
        <label><input type="radio" />{" x"}</label>
        <label><input type="radio" />{" y"}</label>
        <button>Cancel</button>
      </Dialog>,
    );
    const dialog = screen.getByRole("dialog");
    radio("y").focus();
    expect(tab(dialog, true)).toBe(true);               // y is not the first stop: the browser's move, back to x
    radio("x").focus();
    expect(tab(dialog, true)).toBe(false);
    expect(button("Cancel")).toHaveFocus();
  });

  test("only radios make a group: boxes of one name are each a stop, and no box joins a radio's group", async () => {
    render(
      <Dialog title="Boxes" onCancel={() => {}}>
        <label><input type="checkbox" name="scope" defaultChecked />{" p"}</label>
        <label><input type="checkbox" name="scope" />{" q"}</label>
        <label><input type="radio" name="scope" defaultChecked />{" r"}</label>
        <button>Cancel</button>
      </Dialog>,
    );
    const dialog = screen.getByRole("dialog");
    screen.getByRole("checkbox", { name: "q" }).focus();
    expect(tab(dialog, true)).toBe(true);               // q is a stop of its own, not the first: the browser's move
    radio("r").focus();
    expect(tab(dialog, true)).toBe(true);               // r is its own group's stop - not the ticked box p's
    screen.getByRole("checkbox", { name: "p" }).focus();
    expect(tab(dialog, true)).toBe(false);              // p is the first stop
    expect(button("Cancel")).toHaveFocus();
  });

  test("a radio of the page with a dialog group's name is no stop of the dialog: Tab from it comes in", async () => {
    await opened({ start: "any" });
    const stray = document.createElement("input");
    Object.assign(stray, { type: "radio", name: "scope", value: "stray" });
    document.body.appendChild(stray);                   // outside the shell: not made inert
    try {
      stray.focus();
      expect(stray).toHaveFocus();
      expect(tab(stray)).toBe(false);
      expect(radio("any")).toHaveFocus();               // the dialog's first stop: its checked radio
    } finally {
      stray.remove();
    }
  });

  test("between the stops Tab is the browser's own - into the group and out of it", async () => {
    const dialog = await opened({ start: "any" });
    radio("any").focus();
    expect(tab(dialog)).toBe(true);                     // to the field: the browser's move
    screen.getByLabelText("Code").focus();
    expect(tab(dialog, true)).toBe(true);               // back into the group: the browser lands on its checked radio
  });
});

describe("Allow until, with each scope", () => {
  const US = { code: "US", name: "United States (US)" };
  const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
    kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
    at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
    country: { files: US, lookup: null, outside: [US] }, allowances: [] };

  test.each([
    ["These countries only: United States (US)"],
    ["Chosen countries"],
    ["All countries"],
  ])("%s checked: Tab from Cancel lands on it, Shift+Tab from it goes to Cancel", async (scope) => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    fakeServer({ "GET /api/v1/review": { body: { entries: [ENTRY] } } });
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    const dialog = screen.getByRole("dialog");
    const checked = within(dialog).getByRole("radio", { name: scope });
    await user.click(checked);
    within(dialog).getByRole("button", { name: "Cancel" }).focus();
    await user.tab();
    expect(checked).toBeChecked();
    expect(checked).toHaveFocus();
    await user.tab({ shift: true });
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
  });
});
