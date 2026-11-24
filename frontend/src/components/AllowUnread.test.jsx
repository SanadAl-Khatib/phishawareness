// "Allow until" answered with a yes that cannot be read (Phase 7b, review FX85 - my find in FX67; the manager's
// N621). A 200 of another shape, or one that is no JSON at all (a proxy's page): the allowance may have been given
// and - with All countries - the code used. The dialog says so as the sign-in countries' SAVE_UNREAD does: the page
// cannot tell; look at the Allowed list. The code field is emptied and has the focus for the next code (FX43's rule
// for a spent code), not marked: nothing is treated as a wrong code. Before, a 200 of another shape closed the
// dialog with "Allowed.", and a no-JSON one kept the code under "try again". Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";

const ALLOW_UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was "
  + "given. Look at the Allowed list to see it.";
const US = { code: "US", name: "United States (US)" };
const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] }, allowances: [], time_zone: null };

async function dialog(answer, scope) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ "GET /api/v1/review": { body: { entries: [ENTRY] } },
                              "POST /api/v1/review/e1/allow": answer });
  render(<ReviewList role="org_admin" />);
  const user = userEvent.setup();
  await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
    .getByRole("button", { name: "Allow until" }));
  const box = screen.getByRole("dialog");
  await user.click(within(box).getByRole("radio", { name: scope }));
  return { server, user, box };
}
function noJson(status) {
  const fetched = globalThis.fetch;
  vi.stubGlobal("fetch", (url, opts = {}) => (opts.method === "POST" && String(url).endsWith("/allow")
    ? Promise.resolve(new Response("<html>A proxy's own page</html>", { status, headers: { "Content-Type": "text/html" } }))
    : fetched(url, opts)));
}

describe("All countries: the code was used", () => {
  test.each([
    ["an answer of another shape", 200, { body: { ok: true } }],
    ["no JSON (200)", 200, null],
    ["no JSON (202)", 202, null],
  ])("%s: said, the field emptied and focused, not marked", async (_, status, answer) => {
    const { user, box } = await dialog(answer || { body: {} }, "All countries");
    if (!answer) noJson(status);
    await user.type(within(box).getByLabelText("Your code from your authenticator app"), "123456");
    await user.click(within(box).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent(ALLOW_UNREAD));
    const field = within(box).getByLabelText("Your code from your authenticator app");
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(field).not.toHaveAttribute("aria-invalid");
    expect(screen.getByRole("dialog")).toBe(box);                     // not closed as "Allowed."
  });
});

test("these countries only (no code): the same words, the focus on them", async () => {
  const { user, box } = await dialog({ body: { status: "maybe" } }, "These countries only: United States (US)");
  await user.click(within(box).getByRole("button", { name: "Allow" }));
  const alert = within(box).getByRole("alert");
  await waitFor(() => expect(alert).toHaveTextContent(ALLOW_UNREAD));
  expect(alert).toHaveFocus();
});
