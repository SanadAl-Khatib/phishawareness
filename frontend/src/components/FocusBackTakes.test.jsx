// Phase 8's fix round, A-15 = R-7 (WCAG 2.4.3): a dialog that closes gives the focus back where it was - and when
// that control cannot take it now (hidden meanwhile, or disabled), the focus goes to the view on show, its name,
// never to the page's body. The path the reviews found: at a phone's width, Ctrl+K from inside the open drawer closes
// the drawer and opens the command palette; the palette's "before" is the drawer's link, hidden once the drawer is
// closed - Escape left the focus on the body.
import React, { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { focusBack } from "../hooks.js";
import { fakeServer, sections, signIn } from "../test/server.js";
import { fakeMedia } from "../test/window.js";
import Dialog from "./Dialog.jsx";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } };

describe("focusBack: a control that cannot take the focus now (A-15 = R-7)", () => {
  test("a disabled control: the focus goes to the view's name", () => {
    render(<main><h1>People</h1><button type="button" disabled>Export</button></main>);
    focusBack(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByRole("heading", { name: "People" })).toHaveFocus();
  });

  test("a control that takes it keeps it", () => {
    render(<main><h1>People</h1><button type="button">Export</button></main>);
    focusBack(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByRole("button", { name: "Export" })).toHaveFocus();
  });

  test("a dialog whose answer disables the control it came from: closed, the focus on the view's name", async () => {
    function Page() {
      const [open, setOpen] = useState(false);
      const [busy, setBusy] = useState(false);
      return (
        <div className="shell">
          <main>
            <h1>Trends</h1>
            <button type="button" disabled={busy} onClick={() => setOpen(true)}>Recompute</button>
          </main>
          {open && (
            <Dialog title="Recompute the scores?" onCancel={() => setOpen(false)}>
              <button type="button" onClick={() => { setOpen(false); setBusy(true); }}>Recompute now</button>
            </Dialog>
          )}
        </div>
      );
    }
    render(<Page />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Recompute" }));
    expect(screen.getByRole("button", { name: "Recompute now" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Recompute" })).toBeDisabled();
    expect(screen.getByRole("heading", { name: "Trends" })).toHaveFocus();
  });
});

describe("Ctrl+K from inside the phone's open drawer (A-15 = R-7)", () => {
  test("the palette closed by Escape: the focus on the view's name, never on the page's body", async () => {
    fakeMedia({ phone: true });
    // jsdom ignores `inert` and lays nothing out: there, what is inert and a link in the closed drawer take the
    // focus. A browser refuses both - the closed drawer is `visibility: hidden` at a phone's width (styles.css) - and
    // so does this test (as StillThere.test.jsx's, review FX6)
    const real = HTMLElement.prototype.focus;
    vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function focus(...args) {
      if (this.closest("[inert]")) return undefined;
      const drawer = this.closest("#app-nav");
      if (drawer && !drawer.classList.contains("open")) return undefined;
      return real.apply(this, args);
    });
    signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    fakeServer(READS);
    render(<App />);
    await screen.findByRole("banner");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Menu" }));
    expect(within(sections()).getByRole("link", { name: "Overview" })).toHaveFocus();
    await user.keyboard("{Control>}k{/Control}");
    // changed on purpose (A-5): the field is named with the words it shows - found in the palette
    expect(within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox")).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Search the console" })).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });
});
