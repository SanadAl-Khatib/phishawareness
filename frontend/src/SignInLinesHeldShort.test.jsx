// Phase 8, the review's F56c-3 (the front ends' code review; = the accessibility review's A56c-2) with the manager's
// call N1830: R56b-2 holds the lines a super administrator's sign-in brings (the recovery-code line; "Showing
// <organisation>"; the list's failure) until the view's name took the focus or the wait for it ended - and a list of
// organisations that never answers (no answer, no error: the console's reads have no time limit) kept them unsaid for
// as long as it stalled; a screen reader in browse mode moves no focus, so nothing ended the wait. Now the lines wait
// for the name a few seconds only (N1946: five) and are then said, the heading still "Organisations"; the FOCUS still
// waits for the list as built (N1819): the name takes it when the list comes, if the person left it where it was.
// The bound is each wait's own. Only fetch and the clock are replaced.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { CODE, accountBlock, deferred, fakeServer, signInSteps } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE]));
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const LINE = /^You signed in with a recovery code\. You have 2 recovery codes left\./;
const NEVER = () => new Promise(() => {});
const h1 = () => screen.getByRole("heading", { level: 1 });
const wait = (ms) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
// the recovery-code line's live region: beside its seen copy (hidden from screen readers)
const codesRegion = () => screen.getByText(LINE, { selector: '[aria-hidden="true"]' }).parentElement
  .querySelector('[aria-live="polite"]');

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.setItem("phish_org", "t1");
  window.history.replaceState(null, "", "/#/overview");
});
afterEach(() => vi.useRealTimers());

// the owner's sign-in typed, with a recovery code (2 left), the list of organisations answered by `list`; returns once
// the console is drawn - the name's wait began then (its moment: `began`, the clock's)
async function ownerSignsIn(list) {
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(OWNER), ...OF("t1"), ...OF("t2"),
               [CODE]: { body: { ...OWNER, recovery_codes_left: 2 } },
               "GET /api/v1/organisations": list, "GET /api/v1/review": NOT_HERE,
               "GET /api/v1/auth/two-step": NOT_HERE });
  render(<App />);
  await wait(0);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: OWNER.email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a long passphrase here" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
  fireEvent.change(screen.getByLabelText("Code from your authenticator app"), { target: { value: "abcd-efgh-jklm-npqr" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
  expect(screen.getByRole("banner")).toBeInTheDocument();
  return Date.now();
}
// the clock moved to `ms` after `from`
const until = (from, ms) => wait(from + ms - Date.now());

describe("the lines a sign-in brings wait for the view's name a few seconds only (F56c-3, N1830)", () => {
  test("a list that never answers: held five seconds, then said - the heading still \"Organisations\", the focus "
    + "given to nothing", async () => {
    const began = await ownerSignsIn(NEVER);
    await until(began, 4800);
    expect(codesRegion().textContent).toBe("");
    expect(h1()).toHaveTextContent("Organisations");
    await until(began, 5200);
    expect(codesRegion()).toHaveTextContent(LINE);
    expect(h1()).toHaveTextContent("Organisations");
    expect(h1()).not.toHaveFocus();
  });

  test("a list that answers after the lines were said: the name still takes the focus then (N1819) - the line is "
    + "not taken back", async () => {
    const held = deferred();
    const began = await ownerSignsIn(() => held.promise);
    await until(began, 5200);
    expect(codesRegion()).toHaveTextContent(LINE);
    await act(async () => { held.resolve({ body: LIST }); });
    await wait(0);
    expect(h1()).toHaveTextContent("Overview");
    expect(h1()).toHaveFocus();
    expect(codesRegion()).toHaveTextContent(LINE);
  });

  test("each wait holds its lines its own five seconds: one ended early, the next begun - its lines are not let go "
    + "by the first one's clock", async () => {
    const began = await ownerSignsIn(NEVER);
    await until(began, 1000);
    // the person puts the focus elsewhere: this wait is over, its line said (N1819)
    act(() => { within(accountBlock()).getByRole("button", { name: "Sign out" }).focus(); });
    await wait(0);
    expect(codesRegion()).toHaveTextContent(LINE);
    // ... then types an address for another organisation's Trends, the list still read: a new wait, the line held again
    await until(began, 2000);
    await act(async () => { window.location.hash = "#/trends?org=t2"; });
    await wait(0);
    expect(codesRegion().textContent).toBe("");
    await until(began, 6000);                       // the first wait's five seconds are over - not this one's
    expect(codesRegion().textContent).toBe("");
    await until(began, 7400);
    expect(codesRegion()).toHaveTextContent(LINE);
  });
});
