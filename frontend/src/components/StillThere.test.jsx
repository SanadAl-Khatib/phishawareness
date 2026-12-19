import process from "node:process";
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { CODE, LOGIN, accountBlock, deferred, fakeServer, signIn } from "../test/server.js";
import { EXPLANATION_READ } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read
import { localTime } from "../time.js";

// "Still there?" (Phase 6a-1, WCAG 2.2.1): while signed in the console asks
// the server every minute how long the session lasts (asking is not
// activity); two minutes before the idle end it asks the person, who can stay
// (a keepalive) or sign out. Times are the SERVER's (its answer carries `now`).
const MIN = 60_000;
const T0 = Date.parse("2026-10-09T09:00:00Z");
const GET = "GET /api/v1/auth/session";
const KEEP = "POST /api/v1/auth/session/keepalive";
const iso = (ms) => new Date(ms).toISOString();
// the time at `ms` as the page writes it (time.js localTime: the viewer's language - TZ is UTC here), for a pattern:
// a narrow space before AM / PM is read as any space (review FX96 - "0?5:00\sPM|17:00" held only where times are
// written so: not under en-GB's "5:00", en-AU's "5:00 pm", en-CA's "5:00 p.m.", fi-FI's "17.00")
const timeAt = (ms) => localTime(iso(ms)).replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
const never = () => new Promise(() => {});
const wait = (ms) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const at = (ms) => wait(ms - Date.now());              // move the browser's clock to `ms`
const IDLE = "You were signed out after 30 minutes without activity. Sign in again.";
const EXPIRED = "You were signed out because a sign-in lasts at most 8 hours. Sign in again.";

// One server-side session: last activity `seen` (server clock), its 8-hour
// end `ends`; the server's clock runs `skew` ms ahead of the browser's;
// `offline` questions fail and `garbled` ones get an answer that is not a
// session before it answers properly again; `held` (a deferred) holds the
// next question's answer - as it was when asked - until resolved.
function session({ skew = 0, ends = T0 + 8 * 60 * MIN, role = "org_admin", department = null } = {}) {
  const s = { skew, seen: T0 + skew, ends: ends + skew, email: "ana@example.test", offline: 0, garbled: 0,
              held: null, role, department };
  const serverNow = () => Date.now() + s.skew;
  const idleUntil = () => s.seen + 30 * MIN;
  const answer = () => {
    if (serverNow() >= s.ends) return { status: 401, body: { detail: EXPIRED, code: "expired" } };
    if (serverNow() >= idleUntil()) return { status: 401, body: { detail: IDLE, code: "idle" } };
    if (s.role === "dept_viewer" && !s.department) {
      return { status: 403, body: { detail: "This account has no department yet - ask your administrator to set one." } };
    }
    return { body: { role: s.role, tenant_id: "t1", email: s.email, department_scope: s.department,
                     signed_in_until: iso(s.ends), idle_until: iso(idleUntil()), now: iso(serverNow()) } };
  };
  const server = fakeServer({
    [GET]: () => {
      if (s.offline > 0) {
        s.offline -= 1;
        throw new TypeError("Failed to fetch");
      }
      if (s.garbled > 0) {
        s.garbled -= 1;
        return { body: { status: "ok" } };
      }
      const now = answer();
      if (s.held) {
        const held = s.held;
        s.held = null;
        return held.promise.then(() => now);
      }
      return now;
    },
    // a sign-in's two steps (Phase 6b): the session starts with the code
    [LOGIN]: () => ({ body: { next: "code", expires_at: iso(serverNow() + 5 * MIN), email: s.email } }),
    [CODE]: () => {
      s.seen = serverNow();
      return { body: { role: "org_admin", tenant_id: "t1", email: s.email, department_scope: null,
                       signed_in_until: iso(s.ends), recovery_codes_left: null } };
    },
    [KEEP]: () => {
      if (answer().status) return answer();
      s.seen = serverNow();
      return answer();
    },
    "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
    "GET /api/v1/setup/status": { body: { needed: false } },
    "GET /api/v1/tenants/t1/dashboard/summary": never,
    "GET /api/v1/tenants/t1/dashboard/departments": never,
    "GET /api/v1/tenants/t1/dashboard/campaigns": never,
    "GET /api/v1/tenants/t1/dashboard/trend": never,
  });
  return { s, server };
}

async function open() {
  render(<App />);
  await wait(0);
}

// Signs in at the password form on screen: the password, then the code.
async function signInAs(email) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a long passphrase here" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
  fireEvent.change(screen.getByLabelText("Code from your authenticator app"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
}

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  signIn({ email: "ana@example.test" });
  document.cookie = "pa_csrf=csrf-of-this-session; path=/";
});
afterEach(() => {
  vi.useRealTimers();
  process.env.TZ = TZ;
});

test("asks every minute how long the session lasts - and asking never keeps it alive", async () => {
  const { server } = session();
  await open();
  expect(server.sent(GET)).toHaveLength(1);
  await wait(MIN);
  expect(server.sent(GET)).toHaveLength(2);
  await at(T0 + 27 * MIN);
  expect(server.sent(GET).length).toBeGreaterThanOrEqual(28);
  expect(server.sent(KEEP)).toHaveLength(0);
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

describe("two minutes before the idle end", () => {
  test("the console asks: still there?", async () => {
    session();
    await open();
    await at(T0 + 28 * MIN - 1000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await at(T0 + 28 * MIN);
    const dialog = screen.getByRole("alertdialog", { name: "Still there?" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAccessibleDescription(new RegExp(`sign you out at ${timeAt(T0 + 30 * MIN)}\\.`));
    expect(within(dialog).getByRole("button", { name: "Stay signed in" })).toHaveFocus();
    expect(document.querySelector(".shell")).toHaveAttribute("inert");    // nothing behind it reachable
  });

  test("'Stay signed in' keeps the session (with the CSRF value), closes, and gives the focus back", async () => {
    const { s, server } = session();
    await open();
    const headerSignOut = screen.getByRole("button", { name: "Sign out" });
    headerSignOut.focus();
    await at(T0 + 28 * MIN);
    fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
    await wait(0);
    expect(server.sent(KEEP)).toHaveLength(1);
    expect(server.sent(KEEP)[0].headers["X-CSRF-Token"]).toBe("csrf-of-this-session");
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(document.querySelector(".still-signed-in")).toBeEmptyDOMElement();   // the person chose: nothing to explain
    expect(document.querySelector(".shell")).not.toHaveAttribute("inert");
    expect(headerSignOut).toHaveFocus();
    await at(T0 + 56 * MIN - 1000);                   // stayed at 28 min: the next ask is at 56
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await at(T0 + 56 * MIN);
    expect(screen.getByRole("alertdialog", { name: "Still there?" })).toBeInTheDocument();
    s.seen = T0 + 56 * MIN + 1000;                     // this time another tab answers it
    await wait(15_000);
    await wait(0);
    expect(document.querySelector(".still-signed-in")).toHaveTextContent("You are still signed in");
  });

  test("the focus comes back after 'Stay' - with the page behind truly inert, under StrictMode", async () => {
    // review FX6: jsdom ignores `inert`; here, as in a browser, nothing inside it takes the focus
    const focus = HTMLElement.prototype.focus;
    vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function (...args) {
      if (this.closest("[inert]")) return undefined;
      return focus.apply(this, args);
    });
    session();
    render(<React.StrictMode><App /></React.StrictMode>);       // as main.jsx renders it
    await wait(0);
    const headerSignOut = screen.getByRole("button", { name: "Sign out" });
    headerSignOut.focus();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("button", { name: "Stay signed in" })).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
    await wait(0);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(headerSignOut).toHaveFocus();
  });

  test("Escape means stay", async () => {
    const { server } = session();
    await open();
    await at(T0 + 28 * MIN);
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    await wait(0);
    expect(server.sent(KEEP)).toHaveLength(1);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  test("Escape means stay - and closes nothing behind the question (a person's drawer stays)", async () => {
    // review FX5: the question's key must not reach the drawer. Phase 8, P1: the drawer is a dialog of the console
    // now - it hears keys on the document, but not while "Still there?" holds the shell inert
    const { server } = session();
    server.on("GET /api/v1/tenants/t1/dashboard/employees", { body: [{
      employee_id: "e1", full_name: "Dana Fox", department: "IT", seniority_level: null, hrs: 40,
      hrs_band: "Moderate", susceptibility_index: 1, org_risk: 1, campaigns_scored: 1 }] });
    server.on("GET /api/v1/tenants/t1/dashboard/employees/e1", never);
    server.on("GET /api/v1/tenants/t1/dashboard/employees/e1/trend", never);
    server.on(EXPLANATION_READ("t1", "e1"), never);
    await open();
    fireEvent.click(screen.getByRole("link", { name: "People" }));
    await wait(0);
    fireEvent.click(screen.getByText("Dana Fox"));
    await wait(0);
    expect(screen.getByRole("dialog")).toBeInTheDocument();              // the person's drawer
    await at(T0 + 28 * MIN);
    const elsewhere = vi.fn();                                            // any other window listener
    window.addEventListener("keydown", elsewhere);
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    window.removeEventListener("keydown", elsewhere);
    expect(elsewhere).not.toHaveBeenCalled();                             // the key stopped at the dialog
    await wait(0);
    expect(server.sent(KEEP)).toHaveLength(1);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("dialog")).toBeInTheDocument();              // still open
    // something else's Escape - already answered - sent where a key goes, the focused element: the drawer, a dialog
    // listening on the document, leaves it (FR1, RR9 - changed on purpose: sent to window, which the dialog's
    // listener never hears, this check could not fail)
    const answered = new KeyboardEvent("keydown", { key: "Escape", cancelable: true, bubbles: true });
    answered.preventDefault();
    await act(async () => { document.activeElement.dispatchEvent(answered); });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    // its own Escape closes it - a key goes where the focus is (P1: no longer heard on window alone)
    fireEvent.keyDown(document.activeElement, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("'Sign out' signs out", async () => {
    const { server } = session();
    await open();
    await at(T0 + 28 * MIN);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Sign out" }));
    await wait(0);
    await wait(0);
    expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(1);
    expect(server.sent(KEEP)).toHaveLength(0);
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("the next sign-in starts without the last one's question", async () => {
    const { s } = session();
    await open();
    await at(T0 + 28 * MIN);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Sign out" }));
    await wait(0);
    await wait(0);
    s.held = deferred();                               // the new session's first answer is still on its way
    await signInAs("ana@example.test");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  test("a 'Stay' answered only after the next account signed in never reaches that account (FX12)", async () => {
    const { s, server } = session();
    await open();
    await at(T0 + 28 * MIN);
    const held = deferred();
    server.on(KEEP, () => held.promise);
    fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
    await wait(0);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Sign out" }));
    await wait(0);
    await wait(0);
    s.email = "bob@example.test";                          // someone else signs in at this browser
    await signInAs("bob@example.test");
    expect(within(accountBlock()).getByText("bob@example.test")).toBeInTheDocument();
    held.resolve({ body: { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null,
                           signed_in_until: iso(T0 + 8 * 60 * MIN), idle_until: iso(T0 + 58 * MIN),
                           now: iso(Date.now()) } });       // Ana's late answer
    await wait(0);
    expect(screen.queryByRole("heading", { name: "Signed in to another account" })).toBeNull();
    expect(within(accountBlock()).getByText("bob@example.test")).toBeInTheDocument();
  });

  test("an answer that left before 'Stay' cannot bring the question back", async () => {
    const { s } = session();
    await open();
    await at(T0 + 28 * MIN);
    const held = deferred();
    s.held = held;
    await at(T0 + 28 * MIN + 15_000);                  // this question leaves: idle end still at 30 min
    fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
    await wait(0);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    held.resolve();
    await wait(0);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  test("no answer: at the end the signed-out screen says why - and the asking stops", async () => {
    const { server } = session();
    await open();
    await at(T0 + 30 * MIN + 1000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("heading", { name: "Signed out after inactivity" })).toBeInTheDocument();
    const asked = server.sent(GET).length;
    await wait(10 * MIN);
    expect(server.sent(GET)).toHaveLength(asked);
  });

  test("the time left is announced politely, only as it changes - never every second", async () => {
    session();
    await open();
    await at(T0 + 28 * MIN);
    const left = screen.getByText("About 2 minutes left.");
    expect(left).toHaveAttribute("aria-live", "polite");
    await at(T0 + 28 * MIN + 35_000);
    expect(left).toHaveTextContent("About 1 minute left.");
    await at(T0 + 29 * MIN + 35_000);
    expect(left).toHaveTextContent("Less than a minute left.");
  });

  test("the focus stays inside the dialog", async () => {
    session();
    await open();
    await at(T0 + 28 * MIN);
    const dialog = screen.getByRole("alertdialog");
    const [stay, out] = within(dialog).getAllByRole("button");
    out.focus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(stay).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(out).toHaveFocus();
  });

  test("a stay that cannot reach the server says so, and the dialog stays", async () => {
    const { server } = session();
    await open();
    await at(T0 + 28 * MIN);
    server.on(KEEP, () => { throw new TypeError("Failed to fetch"); });
    fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
    await wait(0);
    expect(within(screen.getByRole("alertdialog")).getByRole("alert"))
      .toHaveTextContent("The server cannot be reached - check the connection and try again.");
  });

  test("a stay Block refuses on this network says the server's sentence - no end, the dialog stays (Phase 7b)",
    async () => {
      const said = "This network is outside the countries your organisation trusts. An administrator must "
        + "approve it. Your administrators have been told.";
      const { server } = session();
      await open();
      await at(T0 + 28 * MIN);
      server.on(KEEP, { status: 401, body: { detail: said, code: "outside_country" } });
      fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
      await wait(0);
      expect(within(screen.getByRole("alertdialog")).getByRole("alert")).toHaveTextContent(said);
      expect(screen.queryByRole("heading", { name: "Sign in" })).toBeNull();
    });
});

describe("other tabs and activity", () => {
  test("no answer past the idle end: nothing claims the session is still on (re-review L3)", async () => {
    const { s } = session();
    await open();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    s.offline = 100;                                   // the laptop slept; no network yet on waking
    await at(T0 + 30 * MIN + 5000);
    await wait(0);
    expect(document.querySelector(".still-signed-in")).toBeEmptyDOMElement();
    expect(screen.queryByText(/still signed in/)).toBeNull();
  });

  test("someone stayed in another tab: the dialog goes by itself", async () => {
    const { s, server } = session();
    await open();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    s.seen = T0 + 28 * MIN + 5000;                     // another tab's keepalive
    await wait(15_000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(server.sent(KEEP)).toHaveLength(0);
    await wait(0);
    // FX15: it went by itself - said why (politely, outside the shell)
    const note = document.querySelector(".still-signed-in");
    expect(note).toHaveAttribute("aria-live", "polite");
    expect(note.closest(".shell")).toBeNull();
    expect(note).toHaveTextContent("You are still signed in - the console was used in another tab or window.");
    await at(T0 + 56 * MIN + 5000);                    // asked again: the old note goes, to be said anew
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(note).toBeEmptyDOMElement();
  });

  test("work done meanwhile moves the question later - to the very second", async () => {
    const { s } = session();
    await open();
    await at(T0 + 20 * MIN + 30_000);
    s.seen = T0 + 20 * MIN + 30_000;                   // a request that counted as activity
    await at(T0 + 28 * MIN);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await at(T0 + 48 * MIN + 29_000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await at(T0 + 48 * MIN + 30_000);                  // between two of the minute's questions
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  test("this browser signed in to another account elsewhere: this page stops showing the old one", async () => {
    const { s } = session();
    await open();
    s.email = "bob@example.test";                      // another tab signed in as Bob (one cookie per browser)
    await wait(MIN);
    expect(screen.getByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
    expect(localStorage.getItem("phish_session")).not.toBeNull();   // the other tab's account stays
  });

  test("the same account in other letter case is the same account", async () => {
    const { s } = session();
    await open();
    s.email = "Ana@Example.test";
    await wait(MIN);
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  test("coming back to the tab asks at once", async () => {
    const { server } = session();
    await open();
    await wait(10_000);
    const shown = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    try {
      await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      await wait(0);
      expect(server.sent(GET)).toHaveLength(1);        // leaving the tab asks nothing
      shown.mockReturnValue("visible");
      await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      await wait(0);
    } finally {
      shown.mockRestore();
    }
    expect(server.sent(GET)).toHaveLength(2);
  });

  test("the question at the warning time failing: it still comes on time, and asks again soon", async () => {
    // review FX11: a failed question waited 60 s whatever was known - "Still there?" came late
    const { s, server } = session();
    await open();
    await at(T0 + 28 * MIN - 1000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    s.offline = 1;                                         // the question at 28:00 gets no answer
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog", { name: "Still there?" })).toBeInTheDocument();  // known times
    const asked = server.sent(GET).length;
    await at(T0 + 28 * MIN + 15_000);
    expect(server.sent(GET)).toHaveLength(asked + 1);      // not a minute later
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  test("an answer that is not a session changes nothing and is asked again later", async () => {
    const { s, server } = session();
    s.garbled = 1;
    await open();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    await wait(MIN);
    expect(server.sent(GET)).toHaveLength(2);
    expect(screen.queryByRole("heading", { name: "Signed in to another account" })).toBeNull();
  });

  test("a question that cannot reach the server is asked again a minute later, quietly", async () => {
    const { s, server } = session();
    s.offline = 1;
    await open();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    await wait(MIN);
    expect(server.sent(GET)).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });
});

describe("signed in until", () => {
  const until = () => within(screen.getByRole("main")).getByText(/^Signed in until/);   // the top bar, in main (S7)

  test("the header says until when the sign-in lasts, in local time", async () => {
    session();                                         // 8 hours from 09:00 UTC
    await open();
    expect(until()).toHaveTextContent(new RegExp(`^Signed in until ${timeAt(T0 + 8 * 60 * MIN)}$`));
  });

  test("before the server's first answer it is the sign-in's own; then the server's", async () => {
    signIn({ email: "ana@example.test", signed_in_until: iso(T0 + 7 * 60 * MIN) });
    const { s } = session();
    const held = deferred();
    s.held = held;
    await open();
    expect(until()).toHaveTextContent(new RegExp(`^Signed in until ${timeAt(T0 + 7 * 60 * MIN)}$`));
    held.resolve();
    await wait(0);
    expect(until()).toHaveTextContent(new RegExp(`^Signed in until ${timeAt(T0 + 8 * 60 * MIN)}$`));
  });

  test("in the last 15 minutes: the minutes left (never more than there are), and one polite announcement", async () => {
    session({ ends: T0 + 20 * MIN + 30_000 });         // asked on the minute: 16.5, 15.5, ... minutes left
    await open();
    const said = document.querySelector(".ends-soon");
    expect(said).toHaveAttribute("aria-live", "polite");
    expect(said.closest(".shell")).toBeNull();           // FX13: never inside the inert shell
    await at(T0 + 4 * MIN);
    expect(until()).not.toHaveTextContent("left");
    expect(said).toBeEmptyDOMElement();
    await at(T0 + 5 * MIN);
    // 15.5 minutes left - shown until the next answer, a minute on: never more than there are then
    expect(until()).toHaveTextContent(/\(14 min left\)$/);
    expect(said).toHaveTextContent(
      new RegExp(`^This sign-in ends at ${timeAt(T0 + 20 * MIN + 30_000)} - then you need to sign in again\\.$`));
    const first = said.textContent;
    await at(T0 + 6 * MIN - 1000);                       // just before the next answer: 14.5 left
    expect(until()).toHaveTextContent(/\(14 min left\)$/);
    await at(T0 + 10 * MIN);
    expect(until()).toHaveTextContent(/\(9 min left\)$/);
    expect(said.textContent).toBe(first);              // not said again every minute
  });

  test("a page opened inside the last quarter of an hour still says when it ends (FX13)", async () => {
    signIn({ email: "ana@example.test", signed_in_until: iso(T0 + 10 * MIN) });
    session({ ends: T0 + 10 * MIN });
    const filled = [];
    const watch = new MutationObserver((changes) => changes.forEach((c) => {
      if (c.target.classList?.contains("ends-soon") && c.addedNodes.length) filled.push(c.target.textContent);
    }));
    watch.observe(document.body, { subtree: true, childList: true });
    await open();
    await wait(100);                       // put in a moment after its region (Announce - J2, N906)
    watch.disconnect();
    // filled AFTER it was on screen - a region that appears with its text is not announced
    expect(filled.join(" ")).toMatch(/This sign-in ends at/);
  });

  test("when the 8-hour end comes first anyway, the question says so (FX13, WCAG 2.2.1)", async () => {
    session({ ends: T0 + 40 * MIN });                  // staying cannot give a full half hour
    await open();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog")).toHaveTextContent(
      new RegExp(`Your sign-in ends at ${timeAt(T0 + 40 * MIN)} in any case - staying keeps you until then\\.`));
  });

  test("with the 8-hour end far away the question does not mention it", async () => {
    session();
    await open();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog")).not.toHaveTextContent("in any case");
  });
});

describe("the account's details as the server has them now (review FX10)", () => {
  test("a new department (no sign-out for it) shows at the next answer, and is kept", async () => {
    signIn({ email: "ana@example.test", role: "dept_viewer", department_scope: "Finance" });
    const { s } = session({ role: "dept_viewer", department: "Finance" });
    await open();
    expect(within(accountBlock()).getByText(/dept viewer - Finance/)).toBeInTheDocument();
    s.department = "HR";
    await wait(MIN);
    expect(within(accountBlock()).getByText(/dept viewer - HR/)).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("phish_session")).department_scope).toBe("HR");
    const stored = vi.spyOn(Storage.prototype, "setItem");
    await wait(2 * MIN);                                   // the same details again: nothing to change
    expect(stored).not.toHaveBeenCalled();
  });

  test("a department taken away: the 'No department yet' screen, and the questions stop", async () => {
    signIn({ email: "ana@example.test", role: "dept_viewer", department_scope: "Finance" });
    const { s, server } = session({ role: "dept_viewer", department: "Finance" });
    await open();
    s.department = null;
    await wait(MIN);
    expect(screen.getByRole("heading", { name: "No department yet" })).toBeInTheDocument();
    const asked = server.sent(GET).length;
    await wait(5 * MIN);
    expect(server.sent(GET)).toHaveLength(asked);
  });
});

describe("the server's clock decides, not the browser's", () => {
  test("a browser 5 minutes behind still hears the question 2 minutes before the end", async () => {
    session({ skew: 5 * MIN });
    await open();
    await at(T0 + 28 * MIN);
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText("About 2 minutes left.")).toBeInTheDocument();
  });

  test("the 8-hour end comes first: no question - staying could not help - and the end is heard at once", async () => {
    session({ ends: T0 + 28 * MIN + 30_000 });
    await open();
    await at(T0 + 28 * MIN + 20_000);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await at(T0 + 28 * MIN + 32_000);                  // just after the end, not at the next minute
    expect(screen.getByRole("heading", { name: "Your sign-in has ended" })).toBeInTheDocument();
  });
});
