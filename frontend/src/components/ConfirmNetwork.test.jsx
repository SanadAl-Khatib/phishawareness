import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import App from "../App.jsx";
import { accountBlock, authenticator, deferred, fakeServer, screenTold, signIn, signInSteps, typeCode } from "../test/server.js";
import { localTime } from "../time.js";

// The console's code-to-continue step (Phase 7a, N19): a request from a
// network this sign-in has not used is paused by the server (401
// `confirm_again` - not an end). The console asks for the code in a dialog
// over the page and the paused request goes on; a wrong code or a lock is
// said in the server's words; the 5th wrong code from that network ends the
// sign-in, and the signed-out screen says why.
const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const SESSION = "GET /api/v1/auth/session";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED_SAID = "Too many wrong codes for this account - codes are not checked again for a while.";
const ENDED_SAID = "You were signed out because wrong codes were typed for this sign-in from a network it had not "
  + "used. If that wasn't you, sign in again and " + "go to Security. In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.";
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const OK = { body: { status: "ok" } };

// The overview's first question is paused; asked again, it answers.
function pausedConsole(confirm) {
  signIn({ email: "ana@example.test" });
  return fakeServer({
    [SUMMARY]: [{ status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } }, { body: SCORES }],
    "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
    [CONFIRM]: confirm,
    [LOGOUT]: { status: 204 },
    "GET /api/v1/setup/status": { body: { needed: false } },
  });
}
const asked = () => screen.findByRole("dialog", { name: "Type your code to go on" });
const field = () => screen.getByLabelText("Code from your authenticator app");
async function send(user, box, code) {
  await user.type(field(), code);
  await user.click(within(box).getByRole("button", { name: "Go on" }));
}

test("asks for the code in the server's words over an inert page; the right code lets the paused request go on",
  async () => {
    const user = userEvent.setup();
    const server = pausedConsole(OK);
    render(<App />);
    const box = await asked();
    expect(box).toHaveAccessibleDescription(PAUSED_SAID);
    await waitFor(() => expect(field()).toHaveFocus());
    expect(document.querySelector(".topbar").closest("[inert]")).not.toBeNull();
    expect(within(box).getByText(/No phone at hand\?/)).toBeInTheDocument();
    await send(user, box, "123456");
    expect(await screen.findByText("Employees scored")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector(".topbar").closest("[inert]")).toBeNull();
    expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: "123456" }]);
    expect(server.sent(SUMMARY)).toHaveLength(2);
    expect(screen.queryByText(/Couldn't load overview/)).toBeNull();
  });

test("a wrong code is said, the field is emptied and focused for the next one, and the dialog stays", async () => {
  const user = userEvent.setup();
  pausedConsole([{ status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } }, OK]);
  render(<App />);
  const box = await asked();
  await send(user, box, "000000");
  await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent(WRONG_SAID));
  expect(field()).toHaveValue("");
  expect(field()).toHaveFocus();
  expect(screen.queryByText("Employees scored")).toBeNull();
  await send(user, box, "123456");
  expect(await screen.findByText("Employees scored")).toBeInTheDocument();
});

test("a locked account's refusal says from when codes are checked again", async () => {
  // at midday: the lock ends today, so only its time is said (review FX63 - from 23:45 on, a lock 15 minutes
  // long ends tomorrow and the page rightly says the date too: ConfirmNetworkLockDay.test.jsx)
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 10, 23, 12, 0, 0));
  onTestFinished(() => vi.useRealTimers());
  const user = userEvent.setup();
  const until = new Date(Date.now() + 15 * 60_000).toISOString();
  pausedConsole({ status: 429, headers: { "Retry-After": "900" }, body: { detail: LOCKED_SAID, code: "locked", until } });
  render(<App />);
  const box = await asked();
  await send(user, box, "123456");
  await waitFor(() => expect(within(box).getByRole("alert"))
    .toHaveTextContent(`${LOCKED_SAID} Try again after ${localTime(until)}.`));
  expect(field()).toHaveFocus();
});

test("the 5th wrong code ends the sign-in, and the signed-out screen says why", async () => {
  const user = userEvent.setup();
  const server = pausedConsole({ status: 401, body: { detail: ENDED_SAID, code: "network_code_failed" } });
  render(<App />);
  const box = await asked();
  await send(user, box, "000000");
  expect(await screen.findByRole("heading", { name: "Too many wrong codes" })).toBeInTheDocument();
  await screenTold(ENDED_SAID);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(server.sent(SUMMARY)).toHaveLength(1);
});

test("'Sign out' in the dialog signs out - the paused request is never sent again", async () => {
  const user = userEvent.setup();
  const server = pausedConsole(OK);
  render(<App />);
  const box = await asked();
  await user.click(within(box).getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Password")).toBeInTheDocument();
  expect(server.sent(LOGOUT)).toHaveLength(1);
  expect(server.sent(CONFIRM)).toHaveLength(0);
  expect(server.sent(SUMMARY)).toHaveLength(1);
  expect(screen.queryByRole("dialog")).toBeNull();
  // the next sign-in starts clean: the old question is over
  for (const [key, answer] of Object.entries(signInSteps({ role: "org_admin", tenant_id: "t1",
                                                             email: "ana@example.test", department_scope: null }))) {
    server.on(key, answer);
  }
  await user.type(screen.getByLabelText("Email"), "ana@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  expect(await screen.findByText("Employees scored")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("Escape does not close it - the console goes on only with the code, or signs out", async () => {
  const user = userEvent.setup();
  const server = pausedConsole(OK);
  render(<App />);
  await asked();
  await waitFor(() => expect(field()).toHaveFocus());
  await user.keyboard("{Escape}");
  expect(screen.getByRole("dialog", { name: "Type your code to go on" })).toBeInTheDocument();
  expect(field()).toHaveFocus();
  expect(server.sent(LOGOUT)).toHaveLength(0);
});

test("'Still there?' waits while the code is asked for, and comes once the console can go on", async () => {
  const user = userEvent.setup();
  const server = pausedConsole(OK);
  const now = Date.now();
  const at = (ms) => new Date(now + ms).toISOString();
  // the idle end is a minute away: 'Still there?' is due at once
  server.on(SESSION, { body: { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null,
                               signed_in_until: at(8 * 3600_000), idle_until: at(60_000), now: at(0) } });
  render(<App />);
  const box = await asked();
  expect(await screen.findByText(/Signed in until/)).toBeInTheDocument();      // the watch has its answer
  expect(screen.queryByRole("alertdialog")).toBeNull();
  await send(user, box, "123456");
  expect(await screen.findByRole("alertdialog", { name: "Still there?" })).toBeInTheDocument();
});

// A step-up paused for this network's code (N125): the code that answered the
// pause used the time step of the one typed for the step-up - the backend
// takes each step once, never an earlier one after a later (mfa.py
// _use_step) - so the step-up is not sent again and no wrong code is counted
// on the account; the form says why, its field empty and focused for the next
// code. (authenticator(): a code IS its time step - written in six digits,
// "000100": the code to go on sends only a complete code, A1.)
const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
  + "shows.";
const PAUSE = { status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } };
const REFUSED = { status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } };
function stepUpConsole(routes) {
  // a network's answer comes while no event is being dispatched (a browser's
  // window.event is undefined then): React draws the dialog's end only after
  // the refused step-up is caught. jsdom still holds the last click there, and
  // React would draw at once - an order no browser has.
  const had = Object.getOwnPropertyDescriptor(window, "event");
  Object.defineProperty(window, "event", { configurable: true, get: () => undefined });
  onTestFinished(() => { if (had) Object.defineProperty(window, "event", had); else delete window.event; });
  signIn({ email: "ana@example.test" });
  const app = authenticator();
  const server = fakeServer({
    [SUMMARY]: { body: SCORES },
    "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
    [CONFIRM]: (r) => (app.take(r.json().code) ? OK : REFUSED),
    ...routes(app),
  });
  render(<App />);
  return { server, app, user: userEvent.setup() };
}
async function answerThePause(user, code) {
  const box = await asked();
  await user.type(within(box).getByLabelText("Code from your authenticator app"), code);
  await user.click(within(box).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull());
}

test("a step-up paused for this network's code is not sent again: no wrong code counted; the form says why, "
     + "its field empty and focused for the next code (N125)", async () => {
  const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
  const { server, app, user } = stepUpConsole((a) => ({
    "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
    [RENEW]: [PAUSE, (r) => (a.take(r.json().code) ? { body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } } : REFUSED)],
  }));
  await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
  await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
  const form = screen.getByRole("form", { name: "Make new recovery codes" });
  const code = within(form).getByLabelText("Code from your authenticator app");
  await user.type(code, "000100");
  await user.click(within(form).getByRole("button", { name: "Make new codes" }));
  await answerThePause(user, "000100");            // the code still on screen: right for the network
  await waitFor(() => expect(within(form).getByRole("alert")).toHaveTextContent(CODE_FIRST));
  expect(code).toHaveValue("");
  await waitFor(() => expect(code).toHaveFocus());
  expect(server.sent(RENEW)).toHaveLength(1);
  expect(app.misses).toBe(0);
});

test("so is an administrator's reset of someone's two-step sign-in: the reset dialog says why, its field empty "
     + "and focused (N125)", async () => {
  const USERS = "/api/v1/tenants/t1/manage/users";
  const RESET = `POST ${USERS}/u3/reset-two-step`;
  const OP = { id: "u3", email: "op@example.test", role: "operator", department_scope: null,
               created_at: "2026-09-01T10:00:00Z", status: "active", confirmed: true, two_step: true };
  const { server, app, user } = stepUpConsole((a) => ({
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    [`GET ${USERS}`]: { body: [OP] },
    [RESET]: [PAUSE, (r) => (a.take(r.json().code) ? { status: 204 } : REFUSED)],
  }));
  await user.click(await screen.findByRole("link", { name: "Manage" }));
  await user.click(screen.getByRole("button", { name: "Users" }));
  const row = (await screen.findByText("op@example.test")).closest("tr");
  await user.click(within(row).getByRole("button", { name: "Reset two-step sign-in" }));
  const dialog = screen.getByRole("dialog", { name: "Reset two-step sign-in for op@example.test?" });
  const code = within(dialog).getByLabelText("Code from your own authenticator app");
  await user.type(code, "000100");
  await user.click(within(dialog).getByRole("button", { name: "Reset two-step sign-in" }));
  await answerThePause(user, "000100");
  await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent(CODE_FIRST));
  expect(code).toHaveValue("");
  await waitFor(() => expect(code).toHaveFocus());
  expect(server.sent(RESET)).toHaveLength(1);
  expect(app.misses).toBe(0);
});

// The question's loose ends (review R2, FX16): a second pause right after the
// first gets a fresh question, and a pause first heard while the console was
// not on show (a sign-out the server answered busy) is asked once it is back.
describe("the question's loose ends (FX16)", () => {
  const AGAIN_SAID = "This sign-in is being used from yet another network. Type the code from your authenticator "
    + "app to go on.";
  const AGAIN = { status: 401, body: { detail: AGAIN_SAID, code: "confirm_again" } };
  function browserOrder() {
    // as stepUpConsole: a network's answer comes while no event is being dispatched
    const had = Object.getOwnPropertyDescriptor(window, "event");
    Object.defineProperty(window, "event", { configurable: true, get: () => undefined });
    onTestFinished(() => { if (had) Object.defineProperty(window, "event", had); else delete window.event; });
  }

  test("a pause right after the right code asks again with a fresh dialog: not busy, its field empty", async () => {
    browserOrder();
    signIn({ email: "ana@example.test" });
    const server = fakeServer({
      [SUMMARY]: [PAUSE, AGAIN, { body: SCORES }],
      "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
      [CONFIRM]: OK,
    });
    render(<App />);
    const user = userEvent.setup();
    await send(user, await asked(), "123456");
    await waitFor(() => expect(screen.getByRole("dialog", { name: "Type your code to go on" }))
      .toHaveAccessibleDescription(AGAIN_SAID));
    expect(field()).toHaveValue("");
    const go = within(screen.getByRole("dialog")).getByRole("button", { name: "Go on" });
    expect(go).not.toHaveAttribute("aria-disabled");
    await send(user, screen.getByRole("dialog"), "654321");
    expect(await screen.findByText("Employees scored")).toBeInTheDocument();
    expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: "123456" }, { code: "654321" }]);
  });

  test("a pause first heard while signing out is asked once the console is back (the sign-out answered busy)",
    async () => {
      signIn({ email: "ana@example.test" });
      const held = deferred();
      const out = deferred();
      const server = fakeServer({
        [SUMMARY]: [() => held.promise, { body: SCORES }],
        "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
        "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
        "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
        [CONFIRM]: OK,
        [LOGOUT]: () => out.promise,
      });
      render(<App />);
      const user = userEvent.setup();
      await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
      await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
      expect(await screen.findByText("Signing out...")).toBeInTheDocument();
      held.resolve(PAUSE);                           // heard while the console is not on show
      await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
      await new Promise((resolve) => setTimeout(resolve, 20));
      out.resolve({ status: 503, headers: { "Retry-After": "2" }, body: { detail: "The server is busy." } });
      const box = await asked();
      expect(box).toHaveAccessibleDescription(PAUSED_SAID);
      await send(user, box, "123456");
      expect(await screen.findByText("Employees scored")).toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(server.sent(CONFIRM)).toHaveLength(1);
    });

  test("answered in another tab: when this tab is shown again the dialog goes and the console goes on", async () => {
    signIn({ email: "ana@example.test" });
    const server = fakeServer({
      [SUMMARY]: [PAUSE, { body: SCORES }],
      "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
    });
    render(<App />);
    await asked();
    document.dispatchEvent(new Event("visibilitychange"));      // jsdom's page is "visible"
    expect(await screen.findByText("Employees scored")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(server.sent(SUMMARY)).toHaveLength(2);
    expect(server.sent(CONFIRM)).toHaveLength(0);
  });
});

test("the dialog is never left busy after a right code, should it stay a moment longer (FX16)", async () => {
  const { default: ConfirmNetwork } = await import("./ConfirmNetwork.jsx");
  signIn({ email: "ana@example.test" });
  fakeServer({ [CONFIRM]: OK });
  const confirmed = vi.fn();
  render(<div className="shell"><ConfirmNetwork sentence={PAUSED_SAID} onConfirmed={confirmed} onSignOut={() => {}} /></div>);
  const user = userEvent.setup();
  await send(user, screen.getByRole("dialog"), "123456");
  await waitFor(() => expect(confirmed).toHaveBeenCalledTimes(1));
  expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Go on" })).not.toHaveAttribute("aria-disabled");
});

// The focus has somewhere to go (review A3, FX22): the code asked for while
// "Still there?" shows takes its place - and the element the code dialog would
// give the focus back to (Stay) has left the page. The focus goes to the view
// (its heading, else the view itself), never to the page body.
test("the code asked for over 'Still there?': the focus comes back to the view, never the page body (FX22)",
  async () => {
    signIn({ email: "ana@example.test" });
    const held = deferred();
    const now = Date.now();
    const at = (ms) => new Date(now + ms).toISOString();
    const lasting = (idle) => ({ body: { role: "org_admin", tenant_id: "t1", email: "ana@example.test",
                                         department_scope: null, signed_in_until: at(8 * 3600_000),
                                         idle_until: at(idle), now: at(0) } });
    fakeServer({
      [SUMMARY]: [() => held.promise, { body: SCORES }],
      "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
      [CONFIRM]: OK,
      [SESSION]: lasting(60_000),
      "POST /api/v1/auth/session/keepalive": lasting(30 * 60_000),
    });
    render(<App />);
    const user = userEvent.setup();
    const still = await screen.findByRole("alertdialog", { name: "Still there?" });
    await waitFor(() => expect(within(still).getByRole("button", { name: "Stay signed in" })).toHaveFocus());
    held.resolve(PAUSE);
    await send(user, await asked(), "123456");
    const again = await screen.findByRole("alertdialog", { name: "Still there?" });
    await user.click(within(again).getByRole("button", { name: "Stay signed in" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(document.activeElement).not.toBe(document.body);
    expect(document.querySelector("main").contains(document.activeElement)).toBe(true);
    // the view's first heading: its name, the h1 that opens main since Phase 8's S7 (N734) - an h2 before it
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1, name: "Overview" }));
  });

test("a view without a heading yet: the focus goes to the view itself (FX22)", async () => {
  const { focusBack } = await import("../hooks.js");
  render(<div><main><p>Loading...</p></main><button>Gone soon</button></div>);
  const gone = screen.getByRole("button", { name: "Gone soon" });
  gone.remove();
  focusBack(gone);
  expect(document.querySelector("main")).toHaveFocus();
});
