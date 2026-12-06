// Phase 8, N1565 (chat 55's open point; chat 58 item 3): new recovery codes made with a code whose answer cannot be read
// - a 200 that is no JSON (a proxy's page), or one of another shape - were said as a read that failed: "The server did
// not answer properly (200) - try again in a moment.", the panel still saying "You have 7 recovery codes left." The
// server had replaced the codes: the ones the person had no longer work, the new ones were never shown. Now it is said
// as made (C-4's way for a change): the codes you had no longer work, the new ones cannot be shown, make new ones
// again; the code typed is spent - the field is emptied; and nothing in the panel says the old codes still count. A
// refusal (nothing made) is said as before. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, signIn } from "./test/server.js";

const TWO_STEP = "GET /api/v1/auth/two-step";
const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
const MADE_UNREAD = "New recovery codes were made, but the server's answer could not be read, so they cannot be shown "
  + "- the codes you had no longer work. Make new recovery codes again to get codes you can save.";
const PAGE = () => new Response("<html><body>Proxy</body></html>", { status: 200,
                                                                     headers: { "Content-Type": "text/html" } });
const OPERATOR = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null };

// the renewal's answers in turn: an answer the fake server gives, or PAGE - a 200 that is no JSON, after the fake
// server made the change
async function renewing(answers) {
  signIn(OPERATOR);
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"]
    .map((p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not here" } }])),
    [TWO_STEP]: { body: { recovery_codes_left: 7 } }, [RENEW]: answers.map((a) => (a === PAGE ? { body: {} } : a)) });
  const fake = globalThis.fetch;
  let n = 0;
  vi.stubGlobal("fetch", async (url, opts = {}) => {
    const renewal = new URL(String(url), "http://console.test").pathname === "/api/v1/auth/two-step/recovery-codes";
    if (renewal && answers[Math.min(n++, answers.length - 1)] === PAGE) {
      await fake(url, opts);
      return PAGE();
    }
    return fake(url, opts);
  });
  render(<App />);
  const user = userEvent.setup();
  await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
  await screen.findByText("You have 7 recovery codes left.");
  await user.click(screen.getByRole("button", { name: "Make new recovery codes" }));
  await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
  await user.click(screen.getByRole("button", { name: "Make new codes" }));
  return { server, user };
}
const panel = () => screen.getByRole("heading", { name: "Two-step sign-in" }).closest(".panel");

describe("new recovery codes made, the answer unread (N1565)", () => {
  test("a page in place of the answer: said as made - the old codes no longer work; the code spent; no old count",
    async () => {
      await renewing([PAGE]);
      await waitFor(() => expect(panel()).toHaveTextContent(MADE_UNREAD));
      expect(panel()).not.toHaveTextContent(/try again in a moment/);
      expect(panel()).not.toHaveTextContent(/You have \d+ recovery codes? left/);
      expect(screen.getByLabelText("Code from your authenticator app")).toHaveValue("");
    });

  test("an answer of another shape: the same", async () => {
    await renewing([{ body: { recovery_codes: [] } }]);
    await waitFor(() => expect(panel()).toHaveTextContent(MADE_UNREAD));
    expect(panel()).not.toHaveTextContent(/You have \d+ recovery codes? left/);
  });

  test("the form cancelled: the panel still says so - never the old count; made again, the codes and the count",
    async () => {
      const { user } = await renewing([PAGE, { body: { recovery_codes: CODES } }]);
      await waitFor(() => expect(panel()).toHaveTextContent(MADE_UNREAD));
      await user.click(within(panel()).getByRole("button", { name: "Cancel" }));
      expect(panel()).toHaveTextContent(MADE_UNREAD);
      expect(panel()).not.toHaveTextContent(/You have \d+ recovery codes? left/);
      await user.click(screen.getByRole("button", { name: "Make new recovery codes" }));
      await user.type(screen.getByLabelText("Code from your authenticator app"), "654321");
      await user.click(screen.getByRole("button", { name: "Make new codes" }));
      expect(await screen.findByText(CODES[0])).toBeInTheDocument();
      expect(panel()).not.toHaveTextContent(MADE_UNREAD);
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      expect(await within(panel()).findByText("You have 7 recovery codes left.")).toBeInTheDocument();
      expect(panel()).not.toHaveTextContent(MADE_UNREAD);
    });

  test("a refusal - nothing made: said as before, the count kept", async () => {
    await renewing([{ status: 403, body: { detail: "That code is not right. Type the code your authenticator app "
      + "shows now.", code: "wrong_code" } }]);
    await waitFor(() => expect(panel()).toHaveTextContent("That code is not right."));
    expect(panel()).toHaveTextContent("You have 7 recovery codes left.");
    expect(panel()).not.toHaveTextContent(MADE_UNREAD);
  });
});
