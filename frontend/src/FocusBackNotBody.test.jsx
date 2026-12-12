// Phase 8, the small re-review's A56-9 (the accessibility review's A-9, LOW): a dialog keeps where the focus was when it
// opened and gives it back there when it closes (hooks.focusBack) - "never to the page body". But when nothing had the
// focus, that place WAS the page body: Ctrl+K right after the page loads (nothing is focused on the first draw, N706),
// then Escape; "Still there?" or the code to go on coming with nothing focused; and every dialog opened by a tap on iOS
// Safari or a click on macOS Safari, which give a pressed button no focus (the palette's Close and a tap outside, B4-5).
// `document.body.focus()` "succeeds", so the focus stayed on the body. Now the body counts as nothing: the focus goes to
// the view's name. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { focusBack } from "./hooks.js";
import { fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const reads = Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE]));
const CAMPAIGNS = { "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } };   // the palette's campaigns
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

describe("a dialog opened while nothing had the focus gives it to the view's name - never the page body (A56-9)",
  () => {
    test("focusBack with the page body: the view's heading", () => {
      render(<main><h1 tabIndex={-1}>Overview</h1></main>);
      focusBack(document.body);
      expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    });

    test("Ctrl+K as the page has loaded, then Escape: the view's name has the focus", async () => {
      window.history.replaceState(null, "", "/#/overview");
      signIn(ANA);
      fakeServer({ ...reads, ...CAMPAIGNS });
      render(<App />);
      await screen.findByRole("banner");
      expect(document.activeElement).toBe(document.body);
      const user = userEvent.setup();
      await user.keyboard("{Control>}k{/Control}");
      await screen.findByRole("dialog", { name: "Search the console" });
      await user.keyboard("{Escape}");
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
    });
  });
