// "Allow until" answered with a yes that cannot be read (Phase 7b, review FX85 - N621; review FX99 - the front
// re-review's Q3, N624). A 2xx of another shape, or one that is no JSON at all (a proxy's page): the allowance may
// have been given and - with All countries - the code used. The dialog goes, the list is read again (as after a
// success), and the page says, as an alert - not in the closed dialog, and once - that it cannot tell, and to look at
// the Allowed list; the focus goes to what was said, as after a success. Before (FX85's N589c) the dialog stayed
// open with the sentence: one more press there - with "These countries only" no code is needed - gave a second
// allowance. A refusal (not a yes) is said in the dialog as before (AllowUntil.test.jsx). Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";

const ALLOW_UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was "
  + "given. Look at the Allowed list to see it.";
const ALLOWED_SAID = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const LIST = "GET /api/v1/review";
const ALLOW = "POST /api/v1/review/e1/allow";
const US = { code: "US", name: "United States (US)" };
const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] }, allowances: [], time_zone: null };
const LATER = { ...ENTRY, id: "e2", account: "ben@example.test" };
const THESE = "These countries only: United States (US)";
const CODE_FIELD = "Your code from your authenticator app";

// the list (read again: the entry allowed meanwhile is off it), the dialog open with `scope` chosen; the answer to
// Allow: `answer` from the fake server, or - `noJson` - a proxy's page of that status (the requests counted)
async function allowed(scope, { answer = null, noJson = null } = {}) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [LIST]: [{ body: { entries: [ENTRY, LATER] } }, { body: { entries: [LATER] } }],
                              [ALLOW]: answer || { body: {} } });
  const proxied = [];
  if (noJson) {
    const fetched = globalThis.fetch;
    vi.stubGlobal("fetch", (url, opts = {}) => {
      if (opts.method !== "POST" || !String(url).endsWith("/allow")) return fetched(url, opts);
      proxied.push(JSON.parse(opts.body));
      return Promise.resolve(new Response("<html>A proxy's own page</html>",
                                          { status: noJson, headers: { "Content-Type": "text/html" } }));
    });
  }
  render(<ReviewList role="org_admin" />);
  const user = userEvent.setup();
  await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
    .getByRole("button", { name: "Allow until" }));
  const box = screen.getByRole("dialog");
  await user.click(within(box).getByRole("radio", { name: scope }));
  if (scope === "All countries") await user.type(within(box).getByLabelText(CODE_FIELD), "123456");
  await user.click(within(box).getByRole("button", { name: "Allow" }));
  return { server, proxied, sent: () => server.sent(ALLOW).length + proxied.length };
}

describe("a yes that cannot be read: the dialog goes, the list is read again, the page says so", () => {
  test.each([
    ["All countries - an answer of another shape", "All countries", { answer: { body: { ok: true } } }],
    ["All countries - no JSON (200)", "All countries", { noJson: 200 }],
    ["All countries - no JSON (202)", "All countries", { noJson: 202 }],
    ["These countries only - an answer of another shape", THESE, { answer: { body: { status: "maybe" } } }],
    ["These countries only - no JSON (200)", THESE, { noJson: 200 }],
  ])("%s", async (_, scope, how) => {
    const { server, sent } = await allowed(scope, how);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const alert = screen.getAllByRole("alert")[0];                     // the page's own
    await waitFor(() => expect(alert).toHaveTextContent(ALLOW_UNREAD));
    expect(screen.getAllByText(ALLOW_UNREAD)).toHaveLength(1);        // said once - on the page
    await waitFor(() => expect(alert).toHaveFocus());                 // on what was said, as after a success
    expect(server.sent(LIST)).toHaveLength(2);                        // the list is read again
    expect(screen.queryByText("ana@example.test")).toBeNull();        // ... as it is now
    expect(screen.getAllByRole("status")[0]).not.toHaveTextContent(ALLOWED_SAID);
    expect(sent()).toBe(1);                                           // one press, one request - no dialog to press again
  });
});

describe("no yes at all: said in the dialog as before - it stays open", () => {
  test.each([
    ["the server cannot be reached", () => Promise.reject(new TypeError("Failed to fetch")),
     "The server cannot be reached - check the connection and try again."],
    ["a refusal that is no JSON (a proxy's 502 page)",
     () => Promise.resolve(new Response("<html>Bad gateway</html>", { status: 502,
                                                                      headers: { "Content-Type": "text/html" } })),
     "The server did not answer properly (502) - try again in a moment."],
  ])("%s", async (_, answer, said) => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ [LIST]: { body: { entries: [ENTRY] } } });
    const fetched = globalThis.fetch;
    vi.stubGlobal("fetch", (url, opts = {}) => (opts.method === "POST" ? answer() : fetched(url, opts)));
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    const box = screen.getByRole("dialog");
    await user.click(within(box).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent(said));
    expect(screen.getByRole("dialog")).toBe(box);
    expect(screen.queryByText(ALLOW_UNREAD)).toBeNull();
    expect(server.sent(LIST)).toHaveLength(1);
  });
});

test("the entry still on the list: the sentence said once, the focus on it", async () => {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [LIST]: { body: { entries: [ENTRY] } }, [ALLOW]: { body: { status: "maybe" } } });
  render(<ReviewList role="org_admin" />);
  const user = userEvent.setup();
  const button = within((await screen.findByText("ana@example.test")).closest("li"))
    .getByRole("button", { name: "Allow until" });
  await user.click(button);
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Allow" }));
  const alert = screen.getAllByRole("alert")[0];
  await waitFor(() => expect(alert).toHaveTextContent(ALLOW_UNREAD));
  await waitFor(() => expect(alert).toHaveFocus());
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getAllByText(ALLOW_UNREAD)).toHaveLength(1);
  expect(server.sent(LIST)).toHaveLength(2);
  expect(within(screen.getByText("ana@example.test").closest("li"))
    .getByRole("button", { name: "Allow until" })).toBeInTheDocument();
});
