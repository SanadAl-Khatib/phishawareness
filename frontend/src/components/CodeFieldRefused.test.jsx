// A refused code in the two 7b forms that ask for more than a code - "Allow until" with All countries, and the
// sign-in countries' save - follows the apps' own code-form rule (Phase 7b, review FX43 - A8; N460, amending
// N392 / N403 / N413; 6c FX13, the portal page's refusedAt). A WRONG code empties the field, marks it invalid -
// described by the form's alert, which says why - and gives it the focus for the next code (the person no
// longer goes back five stops while the next code runs out). A code the code to go on used up (NOT_RESENT,
// N125) empties the field and gives it the focus once that question's dialog has gone - unmarked: nothing in it
// was wrong. Every other refusal stays the form's own: its alert has the focus, the field is not marked. The
// mark goes when the form is sent again. Only fetch is replaced (and, at the code to go on, the time a network
// answer comes - as stepUpConsole in ConfirmNetwork.test.jsx).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test } from "vitest";
import App from "../App.jsx";
import ManageSettings from "./ManageSettings.jsx";
import ReviewList from "./ReviewList.jsx";
import { authenticator, fakeServer, signIn } from "../test/server.js";
import { setting } from "../test/signInCountries.jsx";

const CODE = "Your code from your authenticator app";
const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
const WRONG = { status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } };
const LOCKED_SAID = "Too many wrong codes for this account - codes are not checked again for a while.";
const LOCKED = { status: 429, body: { detail: LOCKED_SAID, code: "locked" } };
const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
  + "shows.";
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const PAUSE = { status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } };

// "Allow until" on a sign-in Block stopped
const LIST = "GET /api/v1/review";
const ALLOW = "POST /api/v1/review/e1/allow";
const US = { code: "US", name: "United States (US)" };
const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const BAD_DATE = "Pick a date from today to 30 days from now, by your organisation's own days.";

// the sign-in countries' save
const PAGE = "GET /api/v1/tenants/t1/manage/sign-in-countries";
const SAVE = "PUT /api/v1/tenants/t1/manage/sign-in-countries";
const SCORING = { "GET /api/v1/tenants/t1/manage/settings": { body: {
  aggregation: "blend", blend_alpha: 0.5, aggregation_source: "default", alpha_source: "default",
  default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] } } };
// the server's answer, as the setting page's own tests build it (src/test/signInCountries.jsx)
const BLOCK = setting({ mode: "block", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                        updated_at: "2026-11-18T08:00:00Z", updated_by: "boss@example.test",
                        your_address: { country: "FR", name: "France (FR)", second: null, second_name: null } });
const OWN_SAID = "Your own address now is outside the countries you chose: this setting would stop you too. Add "
  + "your country, or save it from inside one of them. Nothing was saved.";

// the field after a refusal: empty, focused, and marked invalid (described by the alert) or not
async function codeFieldAfter(field, alert, said, { marked }) {
  await waitFor(() => expect(alert).toHaveTextContent(said));
  expect(field).toHaveValue("");
  await waitFor(() => expect(field).toHaveFocus());
  if (marked) {
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveAccessibleDescription(expect.stringContaining(said));
  } else {
    expect(field).not.toHaveAttribute("aria-invalid");
    expect(field).not.toHaveAccessibleDescription(expect.stringContaining(said));
  }
}
// any other refusal: the alert has the focus; the field is not marked (and keeps the code - it was not used)
async function alertAfter(field, alert, said, code = "654321") {
  await waitFor(() => expect(alert).toHaveTextContent(said));
  expect(alert).toHaveFocus();
  expect(field).not.toHaveAttribute("aria-invalid");
  expect(field).not.toHaveAccessibleDescription(expect.stringContaining(said));
  expect(field).toHaveValue(code);
}

describe("Allow until with All countries", () => {
  async function allowAll(answers) {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ [LIST]: { body: { entries: [ENTRY] } }, [ALLOW]: answers });
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("radio", { name: "All countries" }));
    const allow = async (code) => {
      await user.type(within(dialog).getByLabelText(CODE), code);
      await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    };
    return { server, dialog, allow, field: () => within(dialog).getByLabelText(CODE),
             alert: () => within(dialog).getByRole("alert") };
  }

  test("a wrong code: the field emptied, marked invalid - described by the alert - and focused; sent again, the "
       + "mark goes, and the date's refusal stays the alert's", async () => {
    const { allow, field, alert } = await allowAll([WRONG, { status: 422, body: { detail: BAD_DATE } }]);
    await allow("123456");
    await codeFieldAfter(field(), alert(), WRONG_SAID, { marked: true });
    await allow("654321");
    await alertAfter(field(), alert(), BAD_DATE);
  });

  test("a lock on your codes stays the alert's: its focus, the field not marked", async () => {
    const { allow, field, alert } = await allowAll(LOCKED);
    await allow("654321");
    await alertAfter(field(), alert(), LOCKED_SAID);
  });
});

describe("the sign-in countries' save", () => {
  async function savePage(answers) {
    signIn({ role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const server = fakeServer({ ...SCORING, [PAGE]: { body: BLOCK }, [SAVE]: answers });
    render(<ManageSettings tenantId="t1" role="org_admin" />);
    const user = userEvent.setup();
    const sec = (await screen.findByRole("heading", { name: "Sign-in countries" })).closest(".panel");
    await within(sec).findByRole("button", { name: "Save sign-in countries" });
    const save = async (code) => {
      await user.type(within(sec).getByLabelText(CODE), code);
      await user.click(within(sec).getByRole("button", { name: "Save sign-in countries" }));
    };
    return { server, save, field: () => within(sec).getByLabelText(CODE), alert: () => within(sec).getByRole("alert") };
  }

  test("a wrong code: the field emptied, marked invalid - described by the alert - and focused; sent again, the "
       + "mark goes, and a 409 stays the alert's", async () => {
    const { save, field, alert } = await savePage([WRONG, { status: 409, body: { detail: OWN_SAID,
                                                                                code: "own_network_outside" } }]);
    await save("123456");
    await codeFieldAfter(field(), alert(), WRONG_SAID, { marked: true });
    await save("654321");
    await alertAfter(field(), alert(), OWN_SAID);
  });

  test("a lock on your codes stays the alert's", async () => {
    const { save, field, alert } = await savePage(LOCKED);
    await save("654321");
    await alertAfter(field(), alert(), LOCKED_SAID);
  });
});

// The code to go on meanwhile (N19, N125): the step-up is not sent again - its code's time is used - and the
// form says why, its field empty and focused for the next code once the question's dialog has gone; not marked.
describe("after the code to go on, through the console", () => {
  function inTheConsole(routes) {
    // a network's answer comes while no event is being dispatched (a browser's window.event is undefined then):
    // React draws the question's end with the refused step-up - jsdom still holds the last click there
    const had = Object.getOwnPropertyDescriptor(window, "event");
    Object.defineProperty(window, "event", { configurable: true, get: () => undefined });
    onTestFinished(() => { if (had) Object.defineProperty(window, "event", had); else delete window.event; });
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    const app = authenticator();
    const server = fakeServer({
      "GET /api/v1/tenants/t1/dashboard/summary": { body: { scored: 0, campaigns: 0, mean_hrs: 0, max_hrs: 0,
        mean_susceptibility: 0, employees_with_breached_submission: 0, band_distribution: {}, scope: null } },
      "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
      "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
      "POST /api/v1/auth/session/confirm": (r) => (app.take(r.json().code) ? { body: { status: "ok" } } : WRONG),
      ...routes,
    });
    render(<App />);
    return { server, app, user: userEvent.setup() };
  }
  async function answerThePause(user, code) {
    const box = await screen.findByRole("dialog", { name: "Type your code to go on" });
    await user.type(within(box).getByLabelText("Code from your authenticator app"), code);
    await user.click(within(box).getByRole("button", { name: "Go on" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull());
  }

  test("Allow until: the field empty and focused - not marked", async () => {
    const { server, app, user } = inTheConsole({ [LIST]: { body: { entries: [ENTRY] } }, [ALLOW]: PAUSE });
    await user.click(await screen.findByRole("button", { name: "To review" }));
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    const dialog = screen.getByRole("dialog", { name: "Allow sign-ins from outside the trusted countries?" });
    await user.click(within(dialog).getByRole("radio", { name: "All countries" }));
    // six digits, "000100" - the code to go on sends only a complete code (A1); the fake authenticator reads step 100
    await user.type(within(dialog).getByLabelText(CODE), "000100");
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await answerThePause(user, "000100");
    await codeFieldAfter(within(dialog).getByLabelText(CODE), within(dialog).getByRole("alert"), CODE_FIRST,
                         { marked: false });
    expect(server.sent(ALLOW)).toHaveLength(1);
    expect(app.misses).toBe(0);
  });

  test("the save: the field empty and focused - not marked", async () => {
    const { server, app, user } = inTheConsole({ "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...SCORING,
                                            [PAGE]: { body: BLOCK }, [SAVE]: PAUSE });
    await user.click(await screen.findByRole("button", { name: "Manage" }));
    await user.click(screen.getByRole("button", { name: "Settings" }));
    const sec = (await screen.findByRole("heading", { name: "Sign-in countries" })).closest(".panel");
    await user.type(await within(sec).findByLabelText(CODE), "000100");
    await user.click(within(sec).getByRole("button", { name: "Save sign-in countries" }));
    await answerThePause(user, "000100");
    await codeFieldAfter(within(sec).getByLabelText(CODE), within(sec).getByRole("alert"), CODE_FIRST,
                         { marked: false });
    expect(server.sent(SAVE)).toHaveLength(1);
    expect(app.misses).toBe(0);
  });
});
