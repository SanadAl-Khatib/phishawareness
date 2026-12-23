import process from "node:process";
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import Integration from "../Integration.jsx";
import ServiceTokensPanel from "./ServiceTokensPanel.jsx";
import { typeOwnCode } from "../../test/ownCode.js";
import { deferred, fakeServer } from "../../test/server.js";
import { localDate, localDateTime } from "../../time.js";

// Service tokens for the organisation's scripts (Phase 6a-1, Gate 1 Q4): an
// org admin sees them (never a token), makes one for named scopes - shown
// ONCE - and revokes them.
const TOKENS = "/api/v1/tenants/t1/manage/service-tokens";
const SECRET = "pa_svc_" + "A".repeat(43);
const tok = (id, name, extra = {}) => ({
  id, name, scopes: ["events:write"], created_by: "admin@example.test", created_at: "2026-09-01T10:00:00Z",
  expires_at: "2027-09-01T10:00:00Z", last_used_at: null, revoked_at: null, status: "active", ...extra });
const ROWS = [
  tok("st1", "Nightly import", { scopes: ["events:write", "scores:recompute"], last_used_at: "2026-10-08T22:15:00Z" }),
  tok("st2", "Old linker", { scopes: ["campaigns:link"], revoked_at: "2026-09-20T08:00:00Z", status: "revoked" }),
  tok("st3", "Last year's", { expires_at: "2026-09-30T00:00:00Z", status: "expired" }),
  tok("st5", "Ends right now", { expires_at: "2026-10-09T09:00:00Z", status: "expired" }),  // expired AT its end
];
const MADE = { id: "st9", name: "Recompute job", scopes: ["scores:recompute"],
               expires_at: "2027-10-09T09:00:00Z", token: SECRET };

function panel(routes = {}) {
  const server = fakeServer({ [`GET ${TOKENS}`]: { body: ROWS }, ...routes });
  const user = userEvent.setup();       // its own clipboard stands in for the browser's
  render(<ServiceTokensPanel tenantId="t1" />);
  return { server, user };
}
const rowOf = async (name) => (await screen.findByRole("rowheader", { name })).closest("tr");
async function openForm(user) {
  await screen.findByRole("rowheader", { name: "Nightly import" });
  await user.click(screen.getByRole("button", { name: "+ New token" }));
}

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers({ toFake: ["Date"] });            // only the date - a browser clock the server's word beats
  vi.setSystemTime(Date.parse("2026-10-09T09:00:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
  process.env.TZ = TZ;
});

describe("the list", () => {
  test("shows each token's name, what it may do, when it was made and by whom, its end and last use", async () => {
    panel();
    const cells = within(await rowOf("Nightly import")).getAllByRole("cell").map((c) => c.textContent);
    expect(cells[0]).toBe("Send events, Recompute scores");
    // its days and time as the viewer's language writes them (time.js; review FX96 - "2026" and "10:15 PM|22:15"
    // held only where dates and times are written so: not under en-AU's "10:15 pm", fi-FI's "22.15", ar-JO's digits)
    expect(cells[1]).toBe(`${localDate("2026-09-01T10:00:00Z")} by admin@example.test`);
    expect(cells[1]).toMatch(/admin@example\.test/);
    expect(cells[2]).toBe(localDate("2027-09-01T10:00:00Z"));
    expect(cells[3]).toBe(localDateTime("2026-10-08T22:15:00Z"));
    expect(cells[4]).toBe("Active");
    expect(within(await rowOf("Last year's")).getAllByRole("cell")[3]).toHaveTextContent("Never");
  });

  test("says which tokens are revoked or expired - only active ones can be revoked", async () => {
    panel();
    const status = async (name) => within(await rowOf(name)).getAllByRole("cell")[4].textContent;
    expect(await status("Old linker")).toBe("Revoked");
    expect(await status("Last year's")).toBe("Expired");
    expect(await status("Ends right now")).toBe("Expired");
    expect(within(await rowOf("Nightly import")).getByRole("button", { name: "Revoke" })).toBeInTheDocument();
    expect(within(await rowOf("Old linker")).queryByRole("button")).toBeNull();
    expect(within(await rowOf("Last year's")).queryByRole("button")).toBeNull();
  });

  test("goes by the server's word on each token, not this browser's clock (review FX16)", async () => {
    // the browser's clock is a day off either way - the server's state stands
    panel({ [`GET ${TOKENS}`]: { body: [
      tok("st6", "Clock ahead", { expires_at: "2026-10-08T12:00:00Z", status: "active" }),
      tok("st7", "Clock behind", { expires_at: "2026-10-10T12:00:00Z", status: "expired" }),
    ] } });
    const status = async (name) => within(await rowOf(name)).getAllByRole("cell")[4].textContent;
    expect(await status("Clock ahead")).toBe("Active");
    expect(within(await rowOf("Clock ahead")).getByRole("button", { name: "Revoke" })).toBeInTheDocument();
    expect(await status("Clock behind")).toBe("Expired");
    expect(within(await rowOf("Clock behind")).queryByRole("button")).toBeNull();
  });

  test("never shows a token", async () => {
    panel();
    await screen.findByRole("rowheader", { name: "Nightly import" });
    expect(document.body.textContent).not.toMatch(/pa_svc_/);
  });

  test("an organisation without tokens says so", async () => {
    panel({ [`GET ${TOKENS}`]: { body: [] } });
    expect(await screen.findByText("No service tokens yet.")).toBeInTheDocument();
  });

  test("a list that cannot load says why and offers to try again", async () => {
    const { server, user } = panel({ [`GET ${TOKENS}`]: [{ status: 500, body: { detail: "The database is not reachable." } },
                                                          { body: ROWS }] });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("The database is not reachable."));
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("rowheader", { name: "Nightly import" })).toBeInTheDocument();
    expect(server.sent(`GET ${TOKENS}`)).toHaveLength(2);
  });
});

describe("making a token", () => {
  test("a name, what it may do and how long - then the token, shown once", async () => {
    const { server, user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    await openForm(user);
    expect(screen.getByLabelText("Name")).toHaveFocus();
    expect(screen.getByLabelText("Expires after (days)")).toHaveValue(365);
    await user.type(screen.getByLabelText("Name"), "Recompute job");
    await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
    await user.clear(screen.getByLabelText("Expires after (days)"));
    await user.type(screen.getByLabelText("Expires after (days)"), "90");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await waitFor(() => expect(server.sent(`POST ${TOKENS}`)).toHaveLength(1));
    expect(server.sent(`POST ${TOKENS}`)[0].json())
      .toEqual({ name: "Recompute job", scopes: ["scores:recompute"], expires_in_days: 90, code: "123456" });
    const field = await screen.findByLabelText("New service token");
    expect(field).toHaveValue(SECRET);
    expect(field).toHaveAttribute("readonly");
    await waitFor(() => expect(field).toHaveFocus());
    expect(screen.getByRole("status")).toHaveTextContent(
      "Token \"Recompute job\" made. Copy it now - you will not see it again.");
    expect(screen.queryByLabelText("Name")).toBeNull();                       // the form closed
    await waitFor(() => expect(server.sent(`GET ${TOKENS}`)).toHaveLength(2)); // the list again
  });

  test("each scope says what it opens", async () => {
    const { user } = panel();
    await openForm(user);
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes.map((b) => b.value)).toEqual(["events:write", "campaigns:link", "scores:recompute"]);
    expect(boxes.every((b) => !b.checked)).toBe(true);
    expect(screen.getByRole("checkbox", { name: /Send events/ })).toHaveAccessibleDescription(/\/events/);
    expect(screen.getByRole("checkbox", { name: /Link campaigns/ })).toHaveAccessibleDescription(/\/link/);
    expect(screen.getByRole("checkbox", { name: /Recompute scores/ })).toHaveAccessibleDescription(/\/recompute/);
  });

  // review FX8: never a silently disabled button - the form says what is wrong, where (3.3.1/3.3.2)
  const NAME_ERR = "Give the token a name - what uses it.";
  const SCOPE_ERR = "Tick at least one thing it may do.";
  const DAYS_ERR = "Enter whole days from 1 to 365.";
  test.each([
    ["no name", "", true, "365", "Name", NAME_ERR],
    ["only spaces for a name", "   ", true, "365", "Name", NAME_ERR],
    ["nothing it may do", "Job", false, "365", "Send events", SCOPE_ERR],
    ["0 days", "Job", true, "0", "Expires after (days)", DAYS_ERR],
    ["366 days", "Job", true, "366", "Expires after (days)", DAYS_ERR],
    ["part of a day", "Job", true, "1.5", "Expires after (days)", DAYS_ERR],
  ])("%s: nothing is sent, and the form says why at the field", async (_why, name, tick, days, field, said) => {
    const { server, user } = panel();
    await openForm(user);
    if (name) await user.type(screen.getByLabelText("Name"), name);
    if (tick) await user.click(screen.getByRole("checkbox", { name: /Send events/ }));
    await user.clear(screen.getByLabelText("Expires after (days)"));
    await user.type(screen.getByLabelText("Expires after (days)"), days);
    const make = screen.getByRole("button", { name: "Make token" });
    expect(make).toBeEnabled();                           // reachable, never silently disabled
    await user.click(make);
    expect(server.sent(`POST ${TOKENS}`)).toHaveLength(0);
    const wrong = screen.getByLabelText(field, { exact: false });
    expect(wrong).toHaveFocus();                          // the first wrong field
    expect(wrong).toHaveAttribute("aria-invalid", "true");
    expect(wrong).toHaveAccessibleDescription(expect.stringContaining(said));
  });

  test("every problem at once, the focus on the first; fixing one clears its message", async () => {
    const { server, user } = panel();
    await openForm(user);
    await user.clear(screen.getByLabelText("Expires after (days)"));
    await user.click(screen.getByRole("button", { name: "Make token" }));
    expect(screen.getByLabelText("Name")).toHaveFocus();
    for (const text of [NAME_ERR, SCOPE_ERR, DAYS_ERR, "Type the code your authenticator app shows now."]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    await user.type(screen.getByLabelText("Name"), "Job");
    expect(screen.queryByText(NAME_ERR)).toBeNull();
    expect(screen.getByLabelText("Name")).not.toHaveAttribute("aria-invalid");
    expect(server.sent(`POST ${TOKENS}`)).toHaveLength(0);
  });

  test("the scopes say that one is needed", async () => {
    const { user } = panel();
    await openForm(user);
    expect(screen.getByRole("group", { name: "It may (tick at least one)" })).toBeInTheDocument();
  });

  test.each(["1", "365"])("%s days is sent", async (days) => {
    const { server, user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    await openForm(user);
    await user.type(screen.getByLabelText("Name"), "Job");
    await user.click(screen.getByRole("checkbox", { name: /Send events/ }));
    await user.clear(screen.getByLabelText("Expires after (days)"));
    await user.type(screen.getByLabelText("Expires after (days)"), days);
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await waitFor(() => expect(server.sent(`POST ${TOKENS}`)).toHaveLength(1));
    expect(server.sent(`POST ${TOKENS}`)[0].json().expires_in_days).toBe(Number(days));
  });

  test("while it is being made, more clicks send nothing more", async () => {
    const held = deferred();
    const { server, user } = panel({ [`POST ${TOKENS}`]: () => held.promise });
    await openForm(user);
    await user.type(screen.getByLabelText("Name"), "Job");
    await user.click(screen.getByRole("checkbox", { name: /Send events/ }));
    await typeOwnCode(user);
    const make = screen.getByRole("button", { name: "Make token" });
    await user.click(make);
    expect(make).toHaveTextContent("Making...");
    expect(make).toHaveAttribute("aria-disabled", "true");
    await user.click(make);
    expect(server.sent(`POST ${TOKENS}`)).toHaveLength(1);
    held.resolve({ status: 201, body: MADE });
    expect(await screen.findByLabelText("New service token")).toHaveValue(SECRET);
  });

  test("a refusal is the server's sentence, and the form keeps what was typed", async () => {
    const { user } = panel({ [`POST ${TOKENS}`]: { status: 403, body: { detail: "role 'operator' not permitted here" } } });
    await openForm(user);
    await user.type(screen.getByLabelText("Name"), "Job");
    await user.click(screen.getByRole("checkbox", { name: /Send events/ }));
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("role 'operator' not permitted here"));
    expect(screen.getByLabelText("Name")).toHaveValue("Job");
  });
});

describe("the token shown once", () => {
  async function made(user) {
    await openForm(user);
    await user.type(screen.getByLabelText("Name"), "Recompute job");
    await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    return screen.findByLabelText("New service token");
  }

  test("Copy puts it on the clipboard", async () => {
    const { user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    await made(user);
    await user.click(screen.getByRole("button", { name: "Copy New service token" }));     // C-LAST-2's name
    expect(await navigator.clipboard.readText()).toBe(SECRET);
    // its word and name stay (A56c-7): the status region below says it copied
    expect(screen.getByRole("button", { name: "Copy New service token" })).toHaveTextContent(/^Copy$/);
    // said, not only shown on the button (review FX7: a screen reader hears a name change rarely)
    expect(screen.getByRole("status")).toHaveTextContent(
      "Copied to the clipboard. Keep it safe - you will not see it again.");
  });

  test("a blocked clipboard: the token is selected to copy by hand", async () => {
    const { user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    const field = await made(user);
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    field.setSelectionRange(0, 0);
    await user.click(screen.getByRole("button", { name: "Copy New service token" }));
    expect(await screen.findByRole("button", { name: "Copy New service token" })).toBeInTheDocument();
    expect(field.closest(".token-once")).toHaveTextContent(
      "Copying was blocked - the token is selected: press Ctrl+C (or Cmd+C).");
    expect(field).toHaveFocus();
    expect([field.selectionStart, field.selectionEnd]).toEqual([0, SECRET.length]);
    // said, and part of the field's own description (review FX7: else Done loses the token)
    expect(screen.getByRole("status")).toHaveTextContent(
      "Copying was blocked - the token is selected: press Ctrl+C (or Cmd+C).");
    expect(field).toHaveAccessibleDescription(/Copying was blocked/);
  });

  test("Done forgets it - it is gone from the page - and the focus goes back to New token", async () => {
    const { user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    await made(user);
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByLabelText("New service token")).toBeNull();
    expect(document.body.innerHTML).not.toContain(SECRET);
    expect(screen.getByRole("button", { name: "+ New token" })).toHaveFocus();
  });

  test("the scripts' header is spelled out beside it", async () => {
    const { user } = panel({ [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    const field = await made(user);
    expect(field.closest(".token-once")).toHaveTextContent("Authorization: Bearer <token>");
  });
});

describe("revoking", () => {
  test("asks first; then the token stops, the list says so", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const { server, user } = panel({ [`DELETE ${TOKENS}/st1`]: { body: { revoked: "st1" } } });
    const revoke = within(await rowOf("Nightly import")).getByRole("button", { name: "Revoke" });
    await user.click(revoke);
    expect(server.sent(`DELETE ${TOKENS}/st1`)).toHaveLength(0);
    expect(confirm.mock.calls[0][0]).toBe("Revoke \"Nightly import\"? Scripts that use it stop working at once.");
    await user.click(revoke);
    await waitFor(() => expect(server.sent(`DELETE ${TOKENS}/st1`)).toHaveLength(1));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Revoked \"Nightly import\"."));
    expect(screen.getByRole("status")).toHaveFocus();
    expect(server.sent(`GET ${TOKENS}`)).toHaveLength(2);
  });

  test("one at a time: while one is being revoked, no other is", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const held = deferred();
    const { server, user } = panel({ [`DELETE ${TOKENS}/st1`]: () => held.promise,
                                     [`DELETE ${TOKENS}/st4`]: { body: { revoked: "st4" } },
                                     [`GET ${TOKENS}`]: { body: [...ROWS, tok("st4", "Second job")] } });
    await user.click(within(await rowOf("Nightly import")).getByRole("button", { name: "Revoke" }));
    const busy = within(await rowOf("Nightly import")).getByRole("button", { name: "Revoking..." });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    await user.click(within(await rowOf("Second job")).getByRole("button", { name: "Revoke" }));
    expect(server.sent(`DELETE ${TOKENS}/st4`)).toHaveLength(0);
    held.resolve({ body: { revoked: "st1" } });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Revoked \"Nightly import\"."));
  });

  test("a refusal is the server's sentence", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { user } = panel({ [`DELETE ${TOKENS}/st1`]: { status: 404, body: { detail: "service token not found" } } });
    await user.click(within(await rowOf("Nightly import")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("service token not found"));
  });
});

describe("on the Integration page", () => {
  const page = (role) => {
    const never = () => new Promise(() => {});
    fakeServer({
      "GET /api/v1/tenants/t1/manage/integration": { body: {
        tenant_id: "t1", webhook_url: "http://x/webhook", beacon_url: "http://x/beacon", webhook_secret_set: true,
        ingest_token_set: true, portal_service_token_set: false } },
      "GET /api/v1/tenants/t1/manage/integration/status": never,
      "GET /api/v1/tenants/t1/manage/integration/entra/status": never,
      "GET /api/v1/tenants/t1/manage/integration/ldap/status": never,
      "GET /api/v1/tenants/t1/manage/integration/gophish/status": never,
      [`GET ${TOKENS}`]: { body: ROWS },
    });
    render(<Integration tenantId="t1" role={role} />);
  };

  test.each(["org_admin", "super_admin"])("%s sees the panel", async (role) => {
    page(role);
    expect(await screen.findByRole("heading", { name: "Service tokens for scripts" })).toBeInTheDocument();
  });

  test("an operator does not (the server refuses them too)", async () => {
    page("operator");
    await screen.findByRole("heading", { name: "GoPhish webhook" });
    expect(screen.queryByRole("heading", { name: "Service tokens for scripts" })).toBeNull();
  });
});
