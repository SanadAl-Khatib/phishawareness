// The administrators' "To review" list (Phase 7a, N20; Gate 1 Q2, Q4 (a), Q5):
// what the sign-in watch put on the list about the accounts an administrator
// looks after - and marking an entry reviewed, with a note if they like. The
// organisation administrators see their organisation's accounts but their
// own; the super administrator the organisation administrators' own (and
// those of an organisation with no other one) - the server decides (backend
// routes_review.py).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import ReviewList from "./ReviewList.jsx";
import { getReview } from "../api.js";
import { localDateTime } from "../time.js";
import { deferred, fakeServer, signIn } from "../test/server.js";

const LIST = "GET /api/v1/review";
const MARK = (id) => `POST /api/v1/review/${id}/reviewed`;
const AT = "2026-10-28T08:15:00Z";
const LATER = "2026-10-28T09:40:00Z";
const EARLY = "2026-10-20T07:05:00Z";
const when = localDateTime;
const entry = (id, extra = {}) => ({
  id, account: "ana@example.test", role: "operator", organisation: "Contoso", kind: "copied_device", high: true,
  app: "console", browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null,
  reviewed_by: null, note: null, ...extra });
const ANA = entry("e1");
const BEN = entry("e2", { account: "ben@example.test", role: "dept_viewer", kind: "heavy_guessing", high: false,
                          app: "portal_admin", browser: null, network: null, at: EARLY, count: 23 });
const DONE = entry("e9", { reviewed_at: LATER, reviewed_by: "admin@example.test",
                           note: "Asked her - it was her new laptop." });
const QUIET = entry("e8", { account: "cy@example.test", kind: "unfinished", high: false, reviewed_at: LATER,
                            reviewed_by: "other.admin@example.test" });
const open = (...entries) => ({ body: { entries } });
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const PANEL = "What the sign-in watch noticed";        // RA9: the panel does not repeat the view's name
const GONE = "No such entry waits for your review.";
const ANA_LINE = `ana@example.test High risk Signed in with a device cookie copied from another browser `
  + `Operator. Console, Firefox, network 203.0.113.0/24. ${when(AT)}.`;
const BEN_LINE = `ben@example.test Many wrong passwords within an hour (23 times) `
  + `Department viewer. Portal admin pages, unknown browser, unknown network. ${when(EARLY)}.`;

function list(routes = {}, { role = "org_admin" } = {}) {
  signIn({ email: "admin@example.test", role });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [LIST]: open(ANA, BEN), ...routes });
  render(<ReviewList role={role} />);
  return { server, user: userEvent.setup() };
}
const items = async () => {
  await screen.findByRole("heading", { level: 3 });
  return within(screen.getByRole("region")).queryAllByRole("listitem").map((li) => li.textContent);
};
const rowOf = async (account) => (await screen.findByText(account)).closest("li");
const markButton = async (account = "ana@example.test") =>
  within(await rowOf(account)).getByRole("button", { name: "Mark reviewed" });
const statusRegion = () => screen.getAllByRole("status")[0];
const alertRegion = () => screen.getAllByRole("alert")[0];

describe("what waits for review", () => {
  test("whose, how risky, what was noticed and where from - each with Mark reviewed", async () => {
    const { server } = list();
    expect(screen.getByRole("heading", { level: 2, name: PANEL })).toBeInTheDocument();
    await waitFor(async () => expect(await items()).toEqual([`${ANA_LINE}Mark reviewed`, `${BEN_LINE}Mark reviewed`]));
    expect(screen.getByRole("region", { name: "Waiting for review" })).toBeInTheDocument();
    expect(server.sent(LIST)[0].query.get("state")).toBe("open");
    expect(screen.getByText(/your organisation's accounts, but not your own/)).toBeInTheDocument();
  });

  // an unbulleted list loses its list role in WebKit (Safari + VoiceOver): it says it (review A5, FX24)
  test("the list says it is a list, though it shows no bullets (FX24)", async () => {
    list();
    await waitFor(async () => expect(await items()).toHaveLength(2));
    expect(document.querySelector("ul.sec-list")).toHaveAttribute("role", "list");
  });

  test("the super administrator sees each entry's organisation", async () => {
    list({}, { role: "super_admin" });
    await waitFor(async () => expect((await items())[0]).toBe(
      `ana@example.test High risk Signed in with a device cookie copied from another browser `
      + `Contoso, Operator. Console, Firefox, network 203.0.113.0/24. ${when(AT)}.Mark reviewed`));
    expect(screen.getByText(/organisation administrators' own accounts/)).toBeInTheDocument();
  });

  test("each button is described by its entry", async () => {
    list();
    expect(await markButton()).toHaveAccessibleDescription(ANA_LINE);
  });

  test("nothing waiting says so", async () => {
    list({ [LIST]: open() });
    expect(await screen.findByText("Nothing waits for your review.")).toBeInTheDocument();
    expect(await items()).toEqual([]);
  });

  test("the reviewed entries: by whom, when and their note - nothing to press", async () => {
    const { server, user } = list({ [LIST]: (request) => (request.query.get("state") === "reviewed"
      ? open(DONE, QUIET) : open(ANA, BEN)) });
    await rowOf("ben@example.test");
    const waiting = screen.getByRole("button", { name: "Waiting for review" });
    const reviewed = screen.getByRole("button", { name: "Reviewed" });
    expect(waiting).toHaveAttribute("aria-pressed", "true");
    expect(reviewed).toHaveAttribute("aria-pressed", "false");
    await user.click(reviewed);
    expect(await screen.findByRole("region", { name: "Reviewed" })).toBeInTheDocument();
    await waitFor(async () => expect(await items()).toEqual([
      `${ANA_LINE} Reviewed by admin@example.test, ${when(LATER)}. Note: Asked her - it was her new laptop.`,
      `cy@example.test The password was typed - then the sign-in stopped Operator. Console, Firefox, network `
      + `203.0.113.0/24. ${when(AT)}. Reviewed by other.admin@example.test, ${when(LATER)}.`,
    ]));
    expect(server.sent(LIST).map((r) => r.query.get("state"))).toEqual(["open", "reviewed"]);
    expect(reviewed).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("button", { name: "Mark reviewed" })).toBeNull();
    await user.click(waiting);
    expect(await rowOf("ben@example.test")).toBeInTheDocument();
    expect(server.sent(LIST)).toHaveLength(3);
  });

  test("the list already shown is not asked for again", async () => {
    const { server, user } = list();
    await rowOf("ana@example.test");
    await user.click(screen.getByRole("button", { name: "Waiting for review" }));
    expect(await rowOf("ana@example.test")).toBeInTheDocument();
    expect(server.sent(LIST)).toHaveLength(1);
  });

  test("an empty reviewed list says so", async () => {
    const { user } = list({ [LIST]: [open(ANA), open()] });
    await rowOf("ana@example.test");
    await user.click(screen.getByRole("button", { name: "Reviewed" }));
    expect(await screen.findByText("Nothing was reviewed in the last 90 days.")).toBeInTheDocument();
  });

  test("a list that cannot load says why - and Try again asks again", async () => {
    const { server, user } = list({ [LIST]: [{ status: 500, body: { detail: "The database is away." } },
                                             open(ANA)] });
    await waitFor(() => expect(alertRegion()).toHaveTextContent("Could not load the list: The database is away."));
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByRole("heading", { level: 2, name: PANEL })).toHaveFocus();     // the button went
    expect(await rowOf("ana@example.test")).toBeInTheDocument();
    expect(alertRegion()).toBeEmptyDOMElement();
    expect(server.sent(LIST)).toHaveLength(2);
  });

  test("an answer without its entries is no list", async () => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    fakeServer({ [LIST]: { body: { rows: [] } } });
    await expect(getReview("open")).rejects.toThrow("The server did not answer properly (200) - try again in a moment.");
  });

  const kind = (k, count = 1) => open(entry("k", { kind: k, high: false, count }));
  test.each([
    ["new_device", "Signed in from a new device"],
    ["new_network", "Signed in from a new network"],
    ["copied_device", "Signed in with a device cookie copied from another browser"],
    ["tries_used_up", "The password was typed, then too many wrong codes"],
    ["code_lock", "Code checks were locked after too many wrong codes"],
    ["different_browser", "A sign-in was used from another browser and was ended"],
    ["network_code_failed", "Wrong codes were typed from a new network - the sign-in was ended"],
    ["wasnt_me", "They said a sign-in wasn't them"],
    ["wasnt_me_mail_failed", "They said a sign-in wasn't them - the link to choose a new password could not be sent"],     // FX27
    ["device_forgotten", "A device was forgotten"],
    ["unfinished", "The password was typed - then the sign-in stopped"],
    ["bad_code", "The password was typed - then a wrong code"],
    ["network_paused", "A sign-in was asked for the code on a new network"],
    ["heavy_guessing", "Many wrong passwords within an hour"],
    ["a_kind_from_a_later_version", "Something about the account's sign-ins was noticed"],
  ])("the entry %s reads as words", async (k, words) => {
    list({ [LIST]: kind(k) });
    await waitFor(async () => expect(await items()).toEqual([
      `ana@example.test ${words} Operator. Console, Firefox, network 203.0.113.0/24. ${when(AT)}.Mark reviewed`]));
  });
});

describe("marking an entry reviewed", () => {
  const TITLE = "Mark as reviewed?";
  async function marking(routes) {
    const { server, user } = list(routes);
    const button = await markButton();
    await user.click(button);
    const dialog = screen.getByRole("dialog", { name: TITLE });
    return { server, user, button, dialog, note: within(dialog).getByLabelText("Note (optional)") };
  }
  const send = (dialog) => within(dialog).getByRole("button", { name: "Mark reviewed" });

  test("a dialog asks for an optional note; done: the list again, said, the focus on it", async () => {
    const { server, user, dialog, note } = await marking({
      [LIST]: [open(ANA, BEN), open(BEN)], [MARK("e1")]: { body: { status: "reviewed" } } });
    expect(dialog).toHaveAccessibleDescription(
      `Signed in with a device cookie copied from another browser - ana@example.test, ${when(AT)}.`);
    expect(note).toHaveFocus();
    expect(note).toHaveAttribute("maxlength", "500");
    await user.type(note, "  Asked her - it was her new laptop.  ");
    await user.click(send(dialog));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(statusRegion()).toHaveTextContent(MARKED));
    expect(server.sent(MARK("e1"))).toHaveLength(1);
    expect(server.sent(MARK("e1"))[0].json()).toEqual({ note: "Asked her - it was her new laptop." });
    expect(server.sent(MARK("e1"))[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    await waitFor(() => expect(screen.queryByText("ana@example.test")).toBeNull());
    expect(server.sent(LIST)).toHaveLength(2);
    expect(statusRegion()).toHaveFocus();
  });

  test("without a note, none is sent", async () => {
    const { server, user, dialog, note } = await marking({ [MARK("e1")]: { body: { status: "reviewed" } } });
    await user.type(note, "   ");
    await user.click(send(dialog));
    await waitFor(() => expect(statusRegion()).toHaveTextContent(MARKED));
    expect(server.sent(MARK("e1"))[0].json()).toEqual({});
  });

  test("one reviewed meanwhile: the dialog goes, the list comes again, the sentence is said and focused", async () => {
    const { server, user, dialog } = await marking({
      [LIST]: [open(ANA, BEN), open(BEN)], [MARK("e1")]: { status: 404, body: { detail: GONE } } });
    await user.click(send(dialog));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(alertRegion()).toHaveTextContent(GONE));
    await waitFor(() => expect(alertRegion()).toHaveFocus());
    expect(server.sent(LIST)).toHaveLength(2);
    expect(screen.queryByText("ana@example.test")).toBeNull();
    expect(statusRegion()).toBeEmptyDOMElement();
  });

  test("another refusal stays in the dialog, the focus goes to it, and the note stays", async () => {
    const { server, user, dialog, note } = await marking({
      [MARK("e1")]: { status: 503, body: { detail: "The database is busy - try again in a moment." } } });
    await user.type(note, "It was her.");
    await user.click(send(dialog));
    const said = within(dialog).getByRole("alert");
    await waitFor(() => expect(said).toHaveTextContent("The database is busy - try again in a moment."));
    expect(said).toHaveFocus();
    expect(note).toHaveValue("It was her.");
    expect(send(dialog)).not.toHaveAttribute("aria-disabled");
    expect(server.sent(LIST)).toHaveLength(1);
  });

  test("Cancel and Escape close it, and the focus comes back to the entry's button", async () => {
    const { server, user, button, dialog } = await marking();
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button).toHaveFocus();
    await user.click(button);
    expect(screen.getByRole("dialog", { name: TITLE })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button).toHaveFocus();
    expect(server.sent(MARK("e1"))).toHaveLength(0);
  });

  test("while it is on its way, nothing is sent twice and Cancel waits", async () => {
    const held = deferred();
    const { server, user, dialog } = await marking({
      [MARK("e1")]: () => held.promise.then(() => ({ status: 500, body: { detail: "Something broke." } })) });
    await user.click(send(dialog));
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Marking..." })).toBeInTheDocument());
    const busy = within(dialog).getByRole("button", { name: "Marking..." });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    await user.click(busy);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(server.sent(MARK("e1"))).toHaveLength(1);
    held.resolve();
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("Something broke."));
  });
});

describe("in the console", () => {
  const dashboard = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
  const tab = () => screen.queryByRole("button", { name: "To review" });

  test.each([["org_admin"], ["super_admin"]])("%s has the tab - and it needs no organisation", async (role) => {
    signIn({ role, tenant_id: role === "super_admin" ? null : "t1", email: "admin@example.test" });
    const server = fakeServer({ ...dashboard, "GET /api/v1/organisations": { body: [] }, [LIST]: open(ANA) });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "To review" }));
    expect(await screen.findByRole("heading", { level: 2, name: PANEL })).toBeInTheDocument();
    expect(tab()).toHaveAttribute("aria-current", "page");
    expect(await rowOf("ana@example.test")).toBeInTheDocument();
    expect(server.sent(LIST)).toHaveLength(1);
  });

  test("the super administrator's list says whose organisation each entry is", async () => {
    signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
    fakeServer({ "GET /api/v1/organisations": { body: [] }, [LIST]: open(ANA) });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "To review" }));
    expect((await rowOf("ana@example.test")).textContent).toContain("Contoso, Operator.");
  });

  test.each([["operator"], ["dept_viewer"]])("%s has no such tab", async (role) => {
    signIn({ role, tenant_id: "t1", email: "op@example.test", department_scope: role === "dept_viewer" ? "Finance" : null });
    fakeServer({ ...dashboard });
    render(<App />);
    expect(await screen.findByRole("button", { name: "Overview" })).toBeInTheDocument();
    expect(tab()).toBeNull();
  });
});
