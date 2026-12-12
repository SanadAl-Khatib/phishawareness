// Phase 8, the review's R56b-2 (the React review) = A56b-2 (the accessibility review): B4-9 gave the view's name the
// focus first and the lines a sign-in brings after it - a screen reader stops what it says when the focus moves. Since
// R56-4 a super administrator's name waits for the list of organisations, and the lines came first: the recovery-code
// line was put in its region 100 ms after the first draw, then cut by the heading when the list came (said once, never
// again); "Showing <organisation>" and the list's failure (an alert) got their words in the same moment the heading
// took the focus. Now each takes its words only once the name took the focus, or the wait ended without it (the person
// put the focus elsewhere - N1819): heard after the heading. The recovery-code line is SEEN at once, as before. Only
// fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { CODE, deferred, fakeServer, signInSteps } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE]));
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const LINE = /^You signed in with a recovery code\. You have 2 recovery codes left\./;
const h1 = () => screen.getByRole("heading", { level: 1 });
const later = (ms) => act(async () => { await new Promise((resolve) => { setTimeout(resolve, ms); }); });
// the recovery-code line's live region: beside its seen copy (hidden from screen readers)
const codesRegion = () => screen.getByText(LINE, { selector: '[aria-hidden="true"]' }).parentElement
  .querySelector('[aria-live="polite"]');
// the picker's polite line, beside "Open organisation"
const showingLine = () => screen.getByRole("button", { name: "Open organisation" }).parentElement
  .querySelector('[aria-live="polite"]');
// the Organisations panel's alert
const panelAlert = () => screen.getByRole("heading", { level: 2, name: "All organisations" }).closest(".panel")
  .querySelector('[role="alert"]');
// what `region` held at the moment the view's name took the focus
function heardAtFocus(region) {
  const at = { text: null };
  h1().addEventListener("focus", () => { at.text = region().textContent; }, { once: true });
  return at;
}

beforeEach(() => window.history.pushState(null, "", "/"));

// signed out at `hash`, then the owner's sign-in typed - with a recovery code when `recovery`; the list of
// organisations answered by `list`
async function ownerSignsInAt(hash, list, { recovery = false } = {}) {
  window.history.replaceState(null, "", `/${hash}`);
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(OWNER), ...OF("t1"),
               ...(recovery ? { [CODE]: { body: { ...OWNER, recovery_codes_left: 2 } } } : {}),
               "GET /api/v1/organisations": list, "GET /api/v1/review": NOT_HERE,
               "GET /api/v1/auth/two-step": NOT_HERE });
  const page = within(render(<App />).container);
  const user = userEvent.setup({ delay: null });
  await user.type(await page.findByLabelText("Email"), OWNER.email);
  await user.type(page.getByLabelText("Password"), "a long passphrase here");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await user.type(await page.findByLabelText("Code from your authenticator app"),
                  recovery ? "abcd-efgh-jklm-npqr" : "123456");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("banner");
  await later(150);        // past the 100 ms after which a region drawn with its words is filled
  return user;
}

describe("the lines a super administrator's sign-in brings are said after the view's name took the focus "
  + "(R56b-2 = A56b-2)", () => {
  test("the recovery-code line: seen at once; its region empty while the name waits for the list - filled once "
    + "the name took the focus", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    await ownerSignsInAt("#/overview", () => held.promise, { recovery: true });
    expect(h1()).not.toHaveFocus();
    expect(codesRegion().textContent).toBe("");
    const atFocus = heardAtFocus(codesRegion);
    await act(async () => { held.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("Overview");
    expect(atFocus.text).toBe("");
    await waitFor(() => expect(codesRegion()).toHaveTextContent(LINE));
  });

  test("... the wait ended without the focus - the person put it elsewhere: the line is said then, the list still "
    + "read", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    const user = await ownerSignsInAt("#/overview", () => held.promise, { recovery: true });
    expect(codesRegion().textContent).toBe("");
    await user.tab();
    await waitFor(() => expect(codesRegion()).toHaveTextContent(LINE));
    expect(h1()).toHaveTextContent("Organisations");
    await act(async () => { held.resolve({ body: LIST }); });
  });

  test("... another move meanwhile - an address typed for To review, which needs no organisation: the wait is over, "
    + "its name takes the focus and the line is said after it", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    await ownerSignsInAt("#/overview", () => held.promise, { recovery: true });
    expect(codesRegion().textContent).toBe("");
    const atFocus = heardAtFocus(codesRegion);
    await act(async () => { window.location.hash = "#/review"; });
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("To review");
    expect(atFocus.text).toBe("");
    await waitFor(() => expect(codesRegion()).toHaveTextContent(LINE));
    await act(async () => { held.resolve({ body: LIST }); });
  });

  test("\"Showing <organisation>\": its words come after the name took the focus, not with it", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    await ownerSignsInAt("#/overview", () => held.promise);
    const atFocus = heardAtFocus(showingLine);
    await act(async () => { held.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(atFocus.text).toBe("");
    await waitFor(() => expect(showingLine()).toHaveTextContent("Showing Contoso"));
  });

  test("the list could not be read: its alert's words come after \"Organisations\" took the focus", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    await ownerSignsInAt("#/overview", () => held.promise);
    expect(panelAlert().textContent).toBe("");
    const atFocus = heardAtFocus(panelAlert);
    await act(async () => { held.resolve(NOT_HERE); });
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("Organisations");
    expect(atFocus.text).toBe("");
    await waitFor(() => expect(panelAlert().textContent).not.toBe(""));
  });
});
