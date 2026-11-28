// The Account view holds the page while new recovery codes are on screen or
// a change to two-step sign-in is on its way (Phase 6b review FX2 / R2; the
// user's decision of 2026-10-11). The earlier codes stopped working when the
// server answered, and the new ones are shown this once: a click on a tab or
// on another organisation must not throw them away - it is refused, and the
// panel says why. Signing out stays possible.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, deferred, fakeServer, sections, signIn, signInSteps, typeCode } from "./test/server.js";

const TWO_STEP = "GET /api/v1/auth/two-step";
const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
const START = "POST /api/v1/auth/two-step/replace/start";
const CONFIRM = "POST /api/v1/auth/two-step/replace/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
const OPERATOR = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null };
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
const NEW_CODES = { body: { recovery_codes: CODES } };
const SAVE_FIRST = "Save your new recovery codes first - they are shown only this once. Then choose "
  + "\"I have saved them\".";
const WAIT = "Your two-step sign-in is being changed - wait for the answer.";
const TITLE = "Save your new recovery codes";

const account = () => within(accountBlock()).getByRole("button", { name: "Account" });
const tab = (name) => within(sections()).getByRole("button", { name });

// The console with the Account view open and "Make new recovery codes" sent.
async function codesAskedFor() {
  const user = userEvent.setup();
  await user.click(account());
  await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
  await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
  await user.click(screen.getByRole("button", { name: "Make new codes" }));
  return user;
}
async function operatorWithNewCodes(routes = {}) {
  signIn(OPERATOR);
  const server = fakeServer({ ...dashboard("t1"), [TWO_STEP]: { body: { recovery_codes_left: 7 } },
                              [RENEW]: NEW_CODES, ...routes });
  render(<App />);
  const user = await codesAskedFor();
  return { server, user };
}

describe("while new recovery codes are on screen", () => {
  // the whole app: the Account view, new recovery codes made with a code, a tab refused, the codes saved, a tab again - 1.1 s alone, up to 5.2 s beside three whole suites (FX120b)
  test("a tab is refused and the panel says why - until they are saved", async () => {
    const { user } = await operatorWithNewCodes();
    await screen.findByRole("heading", { name: TITLE });
    await user.click(tab("Overview"));
    expect(screen.getByRole("heading", { name: TITLE })).toBeInTheDocument();
    expect(screen.getByText(CODES[0])).toBeInTheDocument();
    expect(await screen.findByText(SAVE_FIRST)).toHaveAttribute("role", "alert");
    expect(tab("Overview")).not.toHaveClass("active");
    expect(account()).toHaveAttribute("aria-current", "page");
    // saved: nothing is held any more
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    expect(screen.queryByText(SAVE_FIRST)).toBeNull();
    await user.click(tab("Overview"));
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
    expect(tab("Overview")).toHaveClass("active");
  }, 20_000);

  test("asked again, it is said again: the region is emptied first", async () => {
    const { user } = await operatorWithNewCodes();
    await screen.findByRole("heading", { name: TITLE });
    await user.click(tab("People"));
    const region = await screen.findByText(SAVE_FIRST);
    await user.click(tab("Trends"));
    expect(region).toBeEmptyDOMElement();                 // an unchanged text would not be announced
    await waitFor(() => expect(region).toHaveTextContent(SAVE_FIRST));
    expect(screen.getByText(CODES[1])).toBeInTheDocument();
  });

  test("another organisation is not opened either", async () => {
    const orgs = [{ id: "o1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 },
                  { id: "o2", name: "Fabrikam", created_at: null, users: 1, invited: 0, employees: 2 }];
    signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
    localStorage.setItem("phish_org", "o1");
    fakeServer({ "GET /api/v1/organisations": { body: orgs }, ...dashboard("o1"), ...dashboard("o2"),
                 [TWO_STEP]: { body: { recovery_codes_left: 7 } }, [RENEW]: NEW_CODES });
    render(<App />);
    await screen.findByText("Showing Contoso");
    const user = await codesAskedFor();
    await screen.findByRole("heading", { name: TITLE });
    await user.selectOptions(screen.getByLabelText("Organisation"), "o2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    expect(screen.getByRole("heading", { name: TITLE })).toBeInTheDocument();
    expect(await screen.findByText(SAVE_FIRST)).toHaveAttribute("role", "alert");
    expect(screen.getByText("Showing Contoso")).toBeInTheDocument();
    // saved: the organisation chosen meanwhile opens
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    expect(await screen.findByText("Showing Fabrikam")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
  });

  // the whole app: new recovery codes made with a code, a sign-out, a sign-in typed (password, code), People - 0.6 s alone, up to 3.0 s beside three whole suites (FX120b)
  test("signing out stays possible - and the next sign-in is held by nothing", async () => {
    const { server, user } = await operatorWithNewCodes({
      [LOGOUT]: { body: { status: "logged_out" } }, "GET /api/v1/setup/status": { body: { needed: false } },
      ...signInSteps(OPERATOR) });
    await screen.findByRole("heading", { name: TITLE });
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await user.type(await screen.findByLabelText("Email"), OPERATOR.email);
    expect(server.sent(LOGOUT)).toHaveLength(1);
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await user.click(await screen.findByRole("button", { name: "People" }));
    expect(tab("People")).toHaveClass("active");
  }, 20_000);
});

describe("while a change is on its way", () => {
  test("a tab is refused, and the codes show when the answer comes", async () => {
    const answer = deferred();
    const { user } = await operatorWithNewCodes({ [RENEW]: () => answer.promise });
    await user.click(tab("Overview"));
    expect(await screen.findByText(WAIT)).toHaveAttribute("role", "alert");
    expect(screen.getByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    expect(tab("Overview")).not.toHaveClass("active");
    answer.resolve(NEW_CODES);
    expect(await screen.findByRole("heading", { name: TITLE })).toBeInTheDocument();
    expect(screen.getByText(CODES[0])).toBeInTheDocument();
    expect(screen.queryByText(WAIT)).toBeNull();          // what it asked to wait for has come
    await user.click(tab("Overview"));
    expect(await screen.findByText(SAVE_FIRST)).toBeInTheDocument();
  });

  // the whole app: the Account view, the authenticator changed with two codes, a tab refused at each step - 0.8 s alone, up to 3.2 s beside three whole suites (FX120b)
  test("so it is while the new app's key, and then its recovery codes, are on their way", async () => {
    const key = deferred();
    const codes = deferred();
    signIn(OPERATOR);
    fakeServer({ ...dashboard("t1"), [TWO_STEP]: { body: { recovery_codes_left: 7 } },
                 [START]: () => key.promise, [CONFIRM]: () => codes.promise });
    render(<App />);
    const user = userEvent.setup();
    await user.click(account());
    await user.click(await screen.findByRole("button", { name: "Change authenticator app" }));
    await user.type(screen.getByLabelText("Code from your current authenticator app, or a recovery code"), "123456");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(tab("Overview"));
    expect(await screen.findByText(WAIT)).toHaveAttribute("role", "alert");
    key.resolve({ body: KEY });
    await user.type(await screen.findByLabelText("Code the new app shows"), "654321");
    expect(screen.queryByText(WAIT)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Use this app" }));
    await user.click(tab("Overview"));
    expect(await screen.findByText(WAIT)).toHaveAttribute("role", "alert");
    expect(tab("Overview")).not.toHaveClass("active");
    codes.resolve(NEW_CODES);
    expect(await screen.findByRole("heading", { name: TITLE })).toBeInTheDocument();
    await user.click(tab("Overview"));
    expect(await screen.findByText(SAVE_FIRST)).toBeInTheDocument();
    expect(screen.getByText(CODES[0])).toBeInTheDocument();
  }, 20_000);

  test("the new app's key on screen, with nothing on its way, holds nothing", async () => {
    signIn(OPERATOR);
    fakeServer({ ...dashboard("t1"), [TWO_STEP]: { body: { recovery_codes_left: 7 } }, [START]: { body: KEY } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(account());
    await user.click(await screen.findByRole("button", { name: "Change authenticator app" }));
    await user.type(screen.getByLabelText("Code from your current authenticator app, or a recovery code"), "123456");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByLabelText("Code the new app shows");
    await user.click(tab("Overview"));                    // the old app still works: nothing is lost
    expect(tab("Overview")).toHaveClass("active");
  });

  test("a change that was refused holds nothing", async () => {
    const refused = { status: 403, body: { detail: "That code is not right.", code: "wrong_code" } };
    const { user } = await operatorWithNewCodes({ [RENEW]: refused });
    await screen.findByText("That code is not right.");
    await user.click(tab("Overview"));
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
    expect(tab("Overview")).toHaveClass("active");
  });

  test("an open form that was not sent holds nothing", async () => {
    signIn(OPERATOR);
    fakeServer({ ...dashboard("t1"), [TWO_STEP]: { body: { recovery_codes_left: 7 } } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(account());
    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
    await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await user.click(tab("Overview"));
    expect(tab("Overview")).toHaveClass("active");
  });
});

// FR1 (the React review's RR3): on a phone the tabs are in the drawer, over the inert page - a move refused while the
// codes are on screen closes the drawer, so the panel's "save first" is seen and heard (FX2), and the focus goes
// back to Menu
describe("on a phone", () => {
  test("a move refused from the drawer closes it: the panel says why, the focus is back on Menu", async () => {
    vi.stubGlobal("matchMedia", (q) => ({ media: q, matches: /max-width: (760|1080)px/.test(q),
                                          addEventListener() {}, removeEventListener() {} }));
    const { user } = await operatorWithNewCodes();
    await screen.findByRole("heading", { name: TITLE });
    const menu = () => screen.getByRole("button", { name: "Menu" });
    await user.click(menu());
    await user.click(tab("Overview"));
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
    expect(await screen.findByText(SAVE_FIRST)).toHaveAttribute("role", "alert");
    expect(menu()).toHaveFocus();
  });
});
