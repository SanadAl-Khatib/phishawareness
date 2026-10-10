// The console's modal dialog (Phase 6b; WAI-ARIA dialog pattern): named and
// described, the focus starts inside and stays inside, Escape cancels, and
// the focus goes back where it was.
import React, { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import Dialog from "./Dialog.jsx";

function Page({ onCancel = () => {}, onOutside = () => {}, children }) {
  const [open, setOpen] = useState(false);
  return (
    <div onKeyDown={onOutside}>          {/* hears what escapes the dialog */}
      <button onClick={() => setOpen(true)}>Open</button>
      <button>Behind</button>
      {open && (
        <Dialog title="Reset it?" describedBy="what" onCancel={() => { onCancel(); setOpen(false); }}>
          <p id="what">This cannot be undone.</p>
          {children || (
            <>
              <input aria-label="Code" />
              <button>Do it</button>
              <button>Cancel</button>
            </>
          )}
        </Dialog>
      )}
    </div>
  );
}

async function opened(props) {
  const user = userEvent.setup();
  render(<Page {...props} />);
  await user.click(screen.getByRole("button", { name: "Open" }));
  return { user, dialog: screen.getByRole("dialog") };
}

test("is a modal dialog named by its title and described by its text", async () => {
  const { dialog } = await opened();
  expect(dialog).toHaveAccessibleName("Reset it?");
  expect(dialog).toHaveAccessibleDescription("This cannot be undone.");
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(screen.getByRole("heading", { name: "Reset it?" })).toBeInTheDocument();
});

test("the focus starts on its first field", async () => {
  await opened();
  expect(screen.getByLabelText("Code")).toHaveFocus();
});

test("without a field the focus starts on its first button", async () => {
  await opened({ children: <><button>Yes</button><button>No</button></> });
  expect(screen.getByRole("button", { name: "Yes" })).toHaveFocus();
});

test("Tab stays inside: from the last stop to the first, and back with Shift", async () => {
  const { dialog } = await opened();
  const first = screen.getByLabelText("Code");
  const last = screen.getByRole("button", { name: "Cancel" });
  last.focus();
  expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(false);          // taken over: not the browser's move
  expect(first).toHaveFocus();
  expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(false);
  expect(last).toHaveFocus();
});

test("between its stops Tab is the browser's own", async () => {
  const { dialog } = await opened();
  const first = screen.getByLabelText("Code");
  const last = screen.getByRole("button", { name: "Cancel" });
  expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(true);           // first -> the next: not prevented
  expect(first).toHaveFocus();
  last.focus();
  expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(true);
  expect(last).toHaveFocus();
  screen.getByRole("button", { name: "Do it" }).focus();
  expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(true);
  expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(true);
});

test("Escape cancels - and is this dialog's alone: nothing behind it hears it", async () => {
  const onCancel = vi.fn();
  const onOutside = vi.fn();
  const { dialog } = await opened({ onCancel, onOutside });
  expect(fireEvent.keyDown(dialog, { key: "Escape" })).toBe(false);
  expect(onCancel).toHaveBeenCalledTimes(1);
  expect(onOutside).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("other keys are not its business", async () => {
  const onCancel = vi.fn();
  const onOutside = vi.fn();
  const { dialog } = await opened({ onCancel, onOutside });
  expect(fireEvent.keyDown(dialog, { key: "Enter" })).toBe(true);
  expect(onCancel).not.toHaveBeenCalled();
  expect(onOutside).toHaveBeenCalledTimes(1);
  const last = screen.getByRole("button", { name: "Cancel" });
  last.focus();
  expect(fireEvent.keyDown(dialog, { key: "Enter" })).toBe(true);      // on the last stop too: only Tab wraps
  expect(last).toHaveFocus();
});

test("closing puts the focus back where it was", async () => {
  const { user } = await opened();
  await user.click(screen.getByRole("button", { name: "Cancel" }));      // (does nothing in this page)
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.getByRole("button", { name: "Open" })).toHaveFocus();
});

test("when what had the focus is gone, closing does not fail", () => {
  function Gone() {
    const [step, setStep] = useState(0);
    return (
      <>
        {step === 0 && <button onClick={() => setStep(1)}>Open and go</button>}
        {step === 1 && <Dialog title="Sure?" describedBy="t" onCancel={() => setStep(2)}><p id="t">Text</p><button>OK</button></Dialog>}
      </>
    );
  }
  render(<Gone />);
  const opener = screen.getByRole("button", { name: "Open and go" });
  opener.focus();
  fireEvent.click(opener);
  expect(screen.getByRole("button", { name: "OK" })).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.body).toHaveFocus();
});

test("works as main.jsx renders it (StrictMode): the focus ends inside", async () => {
  const user = userEvent.setup();
  render(<React.StrictMode><Page /></React.StrictMode>);
  await user.click(screen.getByRole("button", { name: "Open" }));
  expect(screen.getByLabelText("Code")).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(screen.getByRole("button", { name: "Open" })).toHaveFocus();
});
