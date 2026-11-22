// The console's modal dialog (Phase 6b; WAI-ARIA dialog pattern): named and
// described, the focus starts inside and stays inside, Escape cancels, and
// the focus goes back where it was.
import React, { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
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

// Review FX1 (R1 + A1 + R3): a dialog is modal for the whole console - not only for the panel it was opened from.
describe("in the console's shell", () => {
  // As App renders it: a shell with a header, and the opener deep inside an animated panel.
  function Shell({ onCancel = () => {}, children }) {
    return (
      <div className="shell">
        <header><button>Sign out</button></header>
        <main><div className="panel fade-in"><Page onCancel={onCancel}>{children}</Page></div></main>
        <aside inert="">Drawer</aside>
      </div>
    );
  }
  async function inShell(props) {
    const user = userEvent.setup();
    const view = render(<Shell {...props} />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    const shell = view.container.querySelector(".shell");
    return { user, shell, dialog: screen.getByRole("dialog") };
  }
  const outside = () => { document.activeElement?.blur(); return document.body; };

  test("it sits at the top of the shell: no animated or transformed panel can shrink its backdrop", async () => {
    const { shell, dialog } = await inShell();
    const scrim = dialog.closest(".modal-scrim");
    expect(scrim.parentElement).toBe(shell);
    expect(scrim.closest(".fade-in")).toBeNull();
    expect(scrim.closest(".panel")).toBeNull();
  });

  test("while it is open the rest of the shell is inert - and comes back as it was", async () => {
    const { shell, dialog } = await inShell();
    const [header, main, drawer] = [shell.querySelector("header"), shell.querySelector("main"), shell.querySelector("aside")];
    expect(header).toHaveAttribute("inert");
    expect(main).toHaveAttribute("inert");
    expect(dialog.closest(".modal-scrim")).not.toHaveAttribute("inert");
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(header).not.toHaveAttribute("inert");
    expect(main).not.toHaveAttribute("inert");
    expect(drawer).toHaveAttribute("inert");                 // it was inert before: not this dialog's to undo
    expect(screen.getByRole("button", { name: "Open" })).toHaveFocus();     // and the focus is back (after the inert went)
  });

  test("Escape cancels wherever the focus is (a click on the backdrop leaves it on the page)", async () => {
    const onCancel = vi.fn();
    await inShell({ onCancel });
    expect(fireEvent.keyDown(outside(), { key: "Escape" })).toBe(false);
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(fireEvent.keyDown(outside(), { key: "Escape" })).toBe(true);      // closed: it listens no more
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  test("a browser that does not focus a clicked button (Safari): still at the top of the shell", () => {
    const view = render(<Shell />);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));          // the focus stays on the page
    expect(document.body).not.toBe(screen.getByRole("dialog").closest(".modal-scrim").parentElement);
    expect(screen.getByRole("dialog").closest(".modal-scrim").parentElement).toBe(view.container.querySelector(".shell"));
  });

  test("anything given a place in the Tab order is a stop too", async () => {
    const { dialog } = await inShell({ children: <><input aria-label="Code" /><div tabIndex={0}>More</div><div tabIndex={-1}>Not a stop</div></> });
    const last = screen.getByText("More");
    last.focus();
    expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(false);
    expect(screen.getByLabelText("Code")).toHaveFocus();
    expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(false);
    expect(last).toHaveFocus();
  });

  test("Tab from outside the box comes in: forwards to the first stop, backwards to the last", async () => {
    await inShell();
    expect(fireEvent.keyDown(outside(), { key: "Tab" })).toBe(false);
    expect(screen.getByLabelText("Code")).toHaveFocus();
    expect(fireEvent.keyDown(outside(), { key: "Tab", shiftKey: true })).toBe(false);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  test("the box itself takes the focus when its text is clicked - and Shift+Tab from it stays inside", async () => {
    const { dialog } = await inShell();
    expect(dialog).toHaveAttribute("tabindex", "-1");
    dialog.focus();
    expect(dialog).toHaveFocus();
    expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(true);            // forwards: the browser's own move
    expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(false);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  test("a disabled button is no stop: Tab wraps at the last control that can take the focus", async () => {
    const { dialog } = await inShell({ children: <><input aria-label="Code" /><button>Do it</button><button disabled>Later</button></> });
    const last = screen.getByRole("button", { name: "Do it" });
    last.focus();
    expect(fireEvent.keyDown(dialog, { key: "Tab" })).toBe(false);
    expect(screen.getByLabelText("Code")).toHaveFocus();
    expect(fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true })).toBe(false);
    expect(last).toHaveFocus();
  });

  test("the first control that can take the focus gets it - not a disabled one before it", async () => {
    await inShell({ children: <><button disabled>Not yet</button><button>Yes</button></> });
    expect(screen.getByRole("button", { name: "Yes" })).toHaveFocus();
  });

  test("under 'Still there?' (the shell made inert) its keys are not its own", async () => {
    const onCancel = vi.fn();
    const { shell } = await inShell({ onCancel });
    shell.setAttribute("inert", "");                       // App does this while "Still there?" shows
    expect(fireEvent.keyDown(outside(), { key: "Escape" })).toBe(true);
    expect(fireEvent.keyDown(outside(), { key: "Tab" })).toBe(true);
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  test("without a shell (a component on its own) it sits in the page's body", async () => {
    const { dialog } = await opened();
    expect(dialog.closest(".modal-scrim").parentElement).toBe(document.body);
  });
});

// One stack of dialogs (review A2, FX21): a dialog may open over another (the
// code to go on over "Mark reviewed"). When the LOWER one closes first, the
// page behind stays inert and the focus stays in the top one; when the top one
// then closes, the focus goes to where the lower one came from.
describe("a dialog over another (FX21)", () => {
  function Two() {
    const [lower, setLower] = useState(false);
    const [upper, setUpper] = useState(false);
    return (
      <div className="shell">
        <header><button onClick={() => setLower(true)}>Open lower</button></header>
        <main><button>Behind</button></main>
        {lower && (
          <Dialog title="Lower" onCancel={() => setLower(false)}>
            <button onClick={() => setUpper(true)}>Open upper</button>
          </Dialog>
        )}
        {upper && (
          <Dialog title="Upper" onCancel={() => setUpper(false)}>
            <input aria-label="Upper field" />
            <button onClick={() => setLower(false)}>Close the lower one</button>
            <button onClick={() => setUpper(false)}>Done</button>
          </Dialog>
        )}
      </div>
    );
  }
  const inert = (el) => el.closest("[inert]") !== null;

  test("the lower one closes first: the page stays inert, the focus stays in the top one; the top one closes: "
       + "the focus goes where the lower one came from", async () => {
    const user = userEvent.setup();
    render(<Two />);
    const opener = screen.getByRole("button", { name: "Open lower" });
    await user.click(opener);
    await user.click(screen.getByRole("button", { name: "Open upper" }));
    expect(screen.getByLabelText("Upper field")).toHaveFocus();
    const closer = screen.getByRole("button", { name: "Close the lower one" });
    await user.click(closer);
    expect(screen.queryByRole("dialog", { name: "Lower" })).toBeNull();
    expect(inert(document.querySelector("header"))).toBe(true);
    expect(inert(document.querySelector("main"))).toBe(true);
    expect(closer).toHaveFocus();
    expect(inert(screen.getByRole("dialog", { name: "Upper" }))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(inert(document.querySelector("header"))).toBe(false);
    expect(inert(document.querySelector("main"))).toBe(false);
    expect(opener).toHaveFocus();
  });

  test("the top one closes first, as usual: the lower one is live again and the focus goes back into it",
    async () => {
      const user = userEvent.setup();
      render(<Two />);
      await user.click(screen.getByRole("button", { name: "Open lower" }));
      const upperOpener = screen.getByRole("button", { name: "Open upper" });
      await user.click(upperOpener);
      await user.click(screen.getByRole("button", { name: "Done" }));
      expect(inert(screen.getByRole("dialog", { name: "Lower" }))).toBe(false);
      expect(inert(document.querySelector("header"))).toBe(true);
      expect(upperOpener).toHaveFocus();
      await user.keyboard("{Escape}");
      expect(inert(document.querySelector("header"))).toBe(false);
      expect(screen.getByRole("button", { name: "Open lower" })).toHaveFocus();
    });
});

// The focus has somewhere to go (review A3, FX22): the element it came from
// has left the page by the time the dialog closes - the focus goes to the
// view's heading, never to the page body.
test("the element it came from is gone: the focus goes to the view's heading (FX22)", async () => {
  function Gone() {
    const [open, setOpen] = useState(false);
    return (
      <div className="shell">
        <main><h2>People</h2>{!open && <button onClick={() => setOpen(true)}>Open</button>}</main>
        {open && (
          <Dialog title="Gone?" onCancel={() => setOpen(false)}><button>Inside</button></Dialog>
        )}
      </div>
    );
  }
  const user = userEvent.setup();
  render(<Gone />);
  await user.click(screen.getByRole("button", { name: "Open" }));
  expect(screen.getByRole("button", { name: "Inside" })).toHaveFocus();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("heading", { name: "People" })).toHaveFocus();
});
