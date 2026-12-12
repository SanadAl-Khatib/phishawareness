// Phase 8, the seventh browser look (C16's open point, the manager's brief for chat 58, item 2): a code half typed into
// "Type your code to go on" was lost when an account link was pasted and its page then cancelled - the question's
// dialog came back empty (the link's page takes over the whole tab, so the dialog is drawn afresh). Now the console
// keeps what was typed FOR THAT QUESTION and gives it back when the same question's dialog is back - the caret after
// it, the rest typed on. It is kept in the page's memory only (never in the browser's storage, never in the address),
// forgotten when the question is over - answered, ended, a sign-out, another account - and never given to another
// question. Only fetch is replaced (the history is jsdom's own).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, signIn } from "./test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const SUMMARY = `GET ${D}/summary`;
const CONFIRM = "POST /api/v1/auth/session/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const PAUSED = { status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } };
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const LINK = { "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
  organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } };
const HALF = "907";

const asked = () => screen.findByRole("dialog", { name: "Type your code to go on" });
const field = () => screen.getByLabelText("Code from your authenticator app");
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
// everything the browser keeps for this page, as text
const stored = () => [localStorage, sessionStorage].map((s) => Array.from({ length: s.length }, (_, i) => s.key(i))
  .sort().map((k) => `${k}=${s.getItem(k)}`).join("\n")).join("\n--\n");

// the console signed in on its Overview, whose first read is paused for the code (then answered)
function pausedConsole(more = {}) {
  window.history.replaceState(null, "", "/#/");
  signIn(ANA);
  const server = fakeServer({
    [SUMMARY]: [PAUSED, { body: SCORES }],
    [`GET ${D}/departments`]: { body: [] }, [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: [] },
    [CONFIRM]: { body: { status: "ok" } },
    [LOGOUT]: { status: 204 },
    "GET /api/v1/setup/status": { body: { needed: false } },
    ...LINK, ...more,
  });
  render(<App />);
  return { server, user: userEvent.setup() };
}
// an account link pasted into the address, its page shown, then cancelled
async function linkCancelled(user) {
  await act(async () => { window.location.hash = "#link=violet-harbor-ceramic-47"; });
  await settle();
  await screen.findByLabelText("New password");
  expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
}

beforeEach(() => { window.history.replaceState(null, "", "/"); });

describe("a code half typed is kept for its question (the seventh look)", () => {
  test("an account link pasted, its Cancel: the same question comes back with what was typed - the rest typed on",
    async () => {
      const { server, user } = pausedConsole();
      await asked();
      const before = stored();
      await user.type(field(), HALF);
      await linkCancelled(user);
      await asked();
      expect(field()).toHaveValue(HALF);
      expect(field().selectionStart).toBe(HALF.length);             // the caret after it: the rest goes on the end
      await user.type(field(), "123");
      await user.click(within(await asked()).getByRole("button", { name: "Go on" }));
      expect(await screen.findByText("Employees scored")).toBeInTheDocument();
      expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: "907123" }]);
      // the page's memory only: nothing of it in the browser's storage, nor in the address
      expect(stored()).toBe(before);
      expect(window.location.href).not.toContain(HALF);
    });

  test("a code typed, then emptied by a wrong one: the link's Cancel gives back nothing", async () => {
    const { user } = pausedConsole({ [CONFIRM]: { status: 403, body: { detail: "That code is not right. Type the "
      + "code your authenticator app shows now.", code: "wrong_code" } } });
    const box = await asked();
    await user.type(field(), "000000");
    await user.click(within(box).getByRole("button", { name: "Go on" }));
    await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent("That code is not right."));
    expect(field()).toHaveValue("");
    await linkCancelled(user);
    await asked();
    expect(field()).toHaveValue("");
  });

  test("a sign-out pressed in the question (the server busy: the session stays): the question is back - with "
    + "nothing of what was typed", async () => {
    const { server, user } = pausedConsole({ [LOGOUT]: { status: 503, headers: { "Retry-After": "5" },
                                                       body: { detail: "busy" } } });
    const box = await asked();
    await user.type(field(), HALF);
    await user.click(within(box).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
    await screen.findAllByText("Signing out did not finish - the server is busy. Try again in a moment.");
    await asked();
    expect(field()).toHaveValue("");
  });
});
