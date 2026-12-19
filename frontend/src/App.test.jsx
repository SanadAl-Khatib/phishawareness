import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { getSession } from "./api.js";
import { deferred, fakeServer, noticeTold, screenTold, signIn, signInSteps } from "./test/server.js";

const dashboard = (tid, answer) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, answer]));

describe("a department viewer", () => {
  test("without a department sees why, loads nothing, and can sign out", async () => {
    signIn({ role: "dept_viewer", department_scope: null });
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
                                "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    expect(screen.getByRole("heading", { name: "No department yet" })).toBeInTheDocument();
    await screenTold("This account has no department yet - ask your administrator to set one, then sign in "
      + "again.");
    expect(server.requests).toHaveLength(0);
    await userEvent.setup().click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(getSession()).toBeNull();
  });

  test("with a department, the console opens", async () => {
    signIn({ role: "dept_viewer", department_scope: "Finance" });
    const server = fakeServer(dashboard("t1", { status: 500, body: { detail: "not in this test" } }));
    render(<App />);
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/t1/dashboard/summary")).toHaveLength(1));
    expect(screen.queryByRole("heading", { name: "No department yet" })).toBeNull();
  });
});

test("a server still busy after the one retry: the view says so calmly", async () => {
  signIn({ role: "super_admin", tenant_id: null });
  localStorage.setItem("phish_org", "o1");
  const busy = { status: 503, body: { detail: "The server is busy - try again in a moment." },
                 headers: { "Retry-After": "0" } };
  const server = fakeServer({
    "GET /api/v1/organisations": { body: [{ id: "o1", name: "Contoso", created_at: null,
                                            users: 1, invited: 0, employees: 3 }] },
    ...dashboard("o1", busy) });
  render(<App />);
  expect(await screen.findByText("Couldn't load overview: The server is busy - try again in a moment."))
    .toBeInTheDocument();
  expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(2);
});

describe("as main.jsx renders it - inside React.StrictMode (review FX14)", () => {
  test("a first visit reaches the setup screen", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: true } } });
    render(<React.StrictMode><App /></React.StrictMode>);
    expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toBeInTheDocument();
  });

  test("the super admin's organisations load", async () => {
    signIn({ role: "super_admin", tenant_id: null });
    fakeServer({ "GET /api/v1/organisations": { body: [{ id: "o1", name: "Contoso", created_at: null,
                                                          users: 1, invited: 0, employees: 3 }] } });
    render(<React.StrictMode><App /></React.StrictMode>);
    expect(await screen.findByRole("rowheader", { name: "Contoso" })).toBeInTheDocument();
  });
});

// The next two tests sign out and in again, typing the address, the password and the code (review FX119). With
// user-event's default delay it hands the event loop back after EVERY key - about 90 times in the first test: 2-4 s
// alone, 8-12 s beside three full console runs, past Vitest's 5 s. And a test that runs out of time is not stopped:
// the first one's typing went on into the field the NEXT test was typing in ("pvh@reaxsaem phleer.etest" - its
// "phrase here" inside the next test's "v@example.test"), so the next test found no code field. So these two type
// with no delay - each string in one go, which no other test can come between - and keep their queries to their own
// page (`within` its container): a late step finds nothing there.
const typing = () => userEvent.setup({ delay: null });
const typeCodeIn = async (page, user, code = "123456") => {
  await user.type(await page.findByLabelText("Code from your authenticator app"), code);
  await user.click(page.getByRole("button", { name: "Sign in" }));
};

// the whole app: two sign-outs, two sign-ins typed (password, code), the organisations read twice - 1.0 s alone, up to 6.3 s beside three whole suites (FX120b)
test("the next account starts fresh: no organisations, sample note or tab from the last one", async () => {
  const LIST = [{ id: "o1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }];
  const profile = (role, tenant_id) => ({ role, tenant_id, email: `${role}@example.test`,
                                          department_scope: null });
  signIn({ role: "super_admin", tenant_id: null, email: "super_admin@example.test" });
  const again = deferred();
  const server = fakeServer({
    "GET /api/v1/organisations": [{ body: LIST }, () => again.promise],
    "POST /api/v1/seed/synthetic": { status: 404, body: { detail: "Not Found" } },
    "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
    "GET /api/v1/setup/status": { body: { needed: false } },
    ...signInSteps(profile("org_admin", "t1"), profile("super_admin", null)),
    ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }) });
  const page = within(render(<App />).container);
  const user = typing();
  await user.click(await page.findByRole("button", { name: "Load sample data" }));
  await page.findByText("Sample data is only available on a development server.");
  const signInAs = async () => {
    await user.click(page.getByRole("button", { name: "Sign out" }));
    await user.type(await page.findByLabelText("Email"), "x@example.test");
    await user.type(page.getByLabelText("Password"), "a long passphrase here");
    await user.click(page.getByRole("button", { name: "Sign in" }));
    await typeCodeIn(page, user);
  };
  await signInAs();                                                      // an org admin
  await waitFor(() => expect(within(page.getByRole("navigation")).getAllByRole("link")
    .map((b) => b.textContent)).toEqual(["Overview", "People", "Trends", "How this score is calculated",
      "Simulations", "Manage", "To review"]));
  await signInAs();                                                      // a super admin again
  await waitFor(() => expect(server.sent("GET /api/v1/organisations")).toHaveLength(2));
  expect(page.queryByRole("rowheader", { name: "Contoso" })).toBeNull();     // not the last list
  again.resolve({ body: LIST });
  expect(await page.findByRole("rowheader", { name: "Contoso" })).toBeInTheDocument();
  expect(await page.findByRole("button", { name: "Load sample data" })).toBeInTheDocument();
  expect(page.queryByText("Sample data is only available on a development server.")).toBeNull();
  expect(server.sent("GET /api/v1/organisations")).toHaveLength(2);     // loaded afresh
}, 20_000);

test("the next account opens on Overview, whatever tab the last one was on", async () => {
  signIn({ role: "org_admin", tenant_id: "t1" });
  const server = fakeServer({
    ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
    "GET /api/v1/setup/status": { body: { needed: false } },
    ...signInSteps({ role: "dept_viewer", tenant_id: "t1", email: "v@example.test",
                     department_scope: "Finance" }) });
  const page = within(render(<App />).container);
  const user = typing();
  await user.click(await page.findByRole("link", { name: "Manage" }));
  await user.click(page.getByRole("button", { name: "Sign out" }));
  await user.type(await page.findByLabelText("Email"), "v@example.test");
  await user.type(page.getByLabelText("Password"), "a long passphrase here");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await typeCodeIn(page, user);
  await waitFor(() => expect(server.sent("GET /api/v1/tenants/t1/dashboard/summary")).toHaveLength(2));
  expect(page.getByRole("link", { name: "Overview" })).toHaveClass("active");
});

describe("signing out (review FX3)", () => {
  test("sign-in is offered only once the server has ended the old session", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    const held = deferred();
    fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
                 "POST /api/v1/auth/logout": () => held.promise,
                 "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Signing out" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).toBeNull();
    held.resolve({ body: { status: "logged_out" } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("a link used while signed in waits for the old session to end before sign-in", async () => {
    signIn({ email: "someone.else@example.test" });
    const held = deferred();
    fakeServer({
      "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new@example.test",
                                                     organisation: "Contoso", expires_at: null } },
      "POST /api/v1/account/link/complete": { body: { email: "new@example.test", purpose: "invite" } },
      "POST /api/v1/auth/logout": () => held.promise });
    render(<App initialLink={"T".repeat(43)} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New password"), "violet-harbor-ceramic-47");
    await user.type(screen.getByLabelText("Repeat the password"), "violet-harbor-ceramic-47");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByRole("heading", { name: "Signing out" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sign in" })).toBeNull();
    held.resolve({ body: { status: "logged_out" } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(getSession()).toBeNull();
  });
});

describe("a page whose account left, and sign-outs that did not finish (review FX20)", () => {
  const BOB = { role: "super_admin", tenant_id: null, email: "bob@example.test", department_scope: null };
  const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." },
                 headers: { "Retry-After": "5" } };
  const LOGOUT = "POST /api/v1/auth/logout";
  const elsewhere = () => localStorage.setItem("phish_session", JSON.stringify(BOB));   // another tab signs in as Bob
  function consoleFor(routes = {}) {
    signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    const server = fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }), ...routes });
    render(<App />);
    return { server, user: userEvent.setup() };
  }

  test("a change from it is not sent - it says this browser signed in to another account", async () => {
    const { server, user } = consoleFor({ "POST /api/v1/tenants/t1/recompute": { body: { recomputed: 0 } } });
    const button = await screen.findByRole("button", { name: /Recompute/ });
    elsewhere();
    await user.click(button);
    expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
    expect(server.sent("POST /api/v1/tenants/t1/recompute")).toHaveLength(0);
    expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(BOB);
  });

  test("its sign-out is not sent either: Bob stays signed in", async () => {
    const { server, user } = consoleFor({ [LOGOUT]: { body: { status: "logged_out" } } });
    const button = await screen.findByRole("button", { name: "Sign out" });
    elsewhere();
    await user.click(button);
    expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
    expect(server.sent(LOGOUT)).toHaveLength(0);
    expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(BOB);
  });

  test("a sign-out the server was too busy for brings the console back, saying so", async () => {
    const { user } = consoleFor({ [LOGOUT]: BUSY });
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    // changed on purpose (Phase 8, X5): seen in the page's banner, said by the alert region outside the shell
    expect(await screen.findByText("Signing out did not finish - the server is busy. Try again in a moment.",
                                   { selector: ".main .banner" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(getSession()).toMatchObject({ email: "ana@example.test" });
  });

  test("the no-department screen says it too", async () => {
    signIn({ role: "dept_viewer", department_scope: null });
    fakeServer({ [LOGOUT]: BUSY });
    render(<App />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Signing out did not finish - the server is busy. Try again in a moment.");
    expect(screen.getByRole("heading", { name: "No department yet" })).toBeInTheDocument();
  });

  test("a sign-out the server did not confirm: signed out here, and told the sign-in ends by itself", async () => {
    const { user } = consoleFor({ [LOGOUT]: { status: 500, body: { detail: "boom" } } });
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await noticeTold("You are signed out here, but the server did not confirm it - the sign-in ends by "
      + "itself after 30 minutes without use.");
    expect(screen.getByLabelText("Email")).toHaveValue("ana@example.test");
    expect(getSession()).toBeNull();
  });

  test("a link used while signed in moves on even when the old sign-out was busy", async () => {
    signIn({ email: "someone.else@example.test" });
    fakeServer({
      "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new@example.test",
                                                     organisation: "Contoso", expires_at: null } },
      "POST /api/v1/account/link/complete": { body: { email: "new@example.test", purpose: "invite" } },
      [LOGOUT]: BUSY });
    render(<App initialLink={"T".repeat(43)} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New password"), "violet-harbor-ceramic-47");
    await user.type(screen.getByLabelText("Repeat the password"), "violet-harbor-ceramic-47");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("new@example.test");
    expect(getSession()).toBeNull();
  });

  test("an emailed link still works after this browser signed out in another tab (final review FL1)", async () => {
    signIn({ email: "ana@example.test" });
    const server = fakeServer({
      "POST /api/v1/account/link/inspect": { body: { purpose: "reset", email: "ana@example.test",
                                                     organisation: "Contoso", expires_at: null } },
      "POST /api/v1/account/link/complete": { body: { email: "ana@example.test", purpose: "reset" } },
      [LOGOUT]: { body: { status: "logged_out" } } });
    render(<App initialLink={"T".repeat(43)} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New password"), "violet-harbor-ceramic-47");
    localStorage.removeItem("phish_session");             // signed out in the other tab meanwhile
    await user.type(screen.getByLabelText("Repeat the password"), "violet-harbor-ceramic-47");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(server.sent("POST /api/v1/account/link/complete")).toHaveLength(1);
  });

  test("after the poll heard another account, 'Sign in again' still works", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
                 "GET /api/v1/auth/session": { body: { ...BOB, signed_in_until: "2099-01-01T08:00:00Z",
                                                       idle_until: "2099-01-01T00:30:00Z",
                                                       now: "2099-01-01T00:00:00Z" } },
                 "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    elsewhere();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Sign in again" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("no asking how long a session lasts where no console shows (review FX24)", () => {
  const ASKED = "GET /api/v1/auth/session";       // test/server.js answers it by default - so count it
  afterEach(() => { vi.useRealTimers(); });
  const wait = (ms) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

  test("the no-department screen", async () => {
    vi.useFakeTimers();
    signIn({ role: "dept_viewer", department_scope: null });
    const server = fakeServer({});
    render(<App />);
    await wait(3 * 60_000);
    expect(server.sent(ASKED)).toHaveLength(0);
  });

  test("after signing out", async () => {
    vi.useFakeTimers();
    signIn({ role: "org_admin", tenant_id: "t1" });
    const server = fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
                                "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
                                "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await wait(1000);
    expect(server.sent(ASKED)).toHaveLength(1);          // the console asks at once
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await wait(1000);
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await wait(3 * 60_000);
    expect(server.sent(ASKED)).toHaveLength(1);
  });

  test("the account-link page, even while signed in", async () => {
    vi.useFakeTimers();
    signIn({ email: "someone.else@example.test" });
    const server = fakeServer({
      "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new@example.test",
                                                     organisation: "Contoso", expires_at: null } } });
    render(<App initialLink={"T".repeat(43)} />);
    await wait(3 * 60_000);
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
    expect(server.sent(ASKED)).toHaveLength(0);
  });
});

test("the tab that is open says so to a screen reader, as Account does (review FX12)", async () => {
  signIn({ role: "org_admin", tenant_id: "t1" });
  fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
               "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  const user = userEvent.setup();
  const overview = await screen.findByRole("link", { name: "Overview" });
  expect(overview).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("link", { name: "Manage" })).not.toHaveAttribute("aria-current");
  await user.click(screen.getByRole("link", { name: "Manage" }));
  expect(screen.getByRole("link", { name: "Manage" })).toHaveAttribute("aria-current", "page");
  expect(overview).not.toHaveAttribute("aria-current");
});
