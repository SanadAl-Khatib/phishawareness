// Phase 8, the user's Gate 2 choice G1b (plan_p8_g1.md section 7; the security review's changes 4 and 5, N2306,
// N2310): a value shown only once is never shown again after a return from the back-forward cache, whatever the server
// answers - dropped at the return, from the page and from memory, before anything can uncover. A screen of a sign-in
// not finished (the two-step set-up's key, "Save your recovery codes") and an account link's page are covered for
// good: "This page was left", "Start again". A signed-in screen keeps the rest: where the value was, a line says it is
// not shown again and how to get a new one; the Account view's hold ends. Only fetch is replaced; the page's leaving
// and return are `pagehide` / `pageshow`.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { LEFT_TEXT, LEFT_TITLE, awayNumber, installAway, isCovered, screenReplaced, uncover } from "./away.js";

// N2402 (F58r-8): the sentence of a page left for good, by kind - the set-up's is LEFT_TEXT
const LEFT_LINK = "It is not shown again after you have left it. To go on, open the link in your e-mail again.";
const LEFT_CODES = "It is not shown again after you have left it. If you did not save your recovery codes, start "
  + "again and make new ones under Account.";
import Entrance from "./components/Entrance.jsx";
import Integration from "./components/Integration.jsx";
import ServiceTokensPanel from "./components/integration/ServiceTokensPanel.jsx";
import { answerSecret, typeOwnCode } from "./test/ownCode.js";
import { LOGIN, accountBlock, deferred, fakeServer, inMinutes, sections, signIn } from "./test/server.js";

installAway();
const SESSION = "GET /api/v1/auth/session";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
const PROFILE = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null,
                  signed_in_until: "2026-10-11T04:00:00+00:00" };
const ONCE = "This was shown once and is not shown again after the page was left.";
const page = (type) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: true });
  return e;
};
const leave = () => act(async () => { window.dispatchEvent(page("pagehide")); });
const comeBack = () => act(async () => { window.dispatchEvent(page("pageshow")); });
const cover = () => document.querySelector(".away-cover");
const coverSays = () => [cover().querySelector("h1").textContent, cover().querySelector("[role=status]").textContent];
// "Start again": the page loaded fresh - covered until the page itself is replaced (F58-2)
const startAgain = () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { ...window.location, reload });
  within(cover()).getByRole("button", { name: "Start again" }).click();
  vi.unstubAllGlobals();
  expect(reload).toHaveBeenCalledTimes(1);
  expect(isCovered()).toBe(true);
  expect(cover().hidden).toBe(false);
  return reload;
};
afterEach(() => screenReplaced());

describe("a sign-in not finished: covered for good - Start again", () => {
  async function atSetUp(routes = {}) {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } },
      [LOGIN]: { body: { next: "set_up", expires_at: inMinutes(5), email: "op@example.test" } },
      "POST /api/v1/auth/totp/start": { body: KEY }, ...routes });
    const user = userEvent.setup();
    render(<Entrance onSession={() => {}} />);
    await user.type(await screen.findByLabelText("Email"), "op@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText(KEY.secret);
    return user;
  }

  test("the set-up's key: this page was left - the key gone at the return, never uncovered", async () => {
    await atSetUp();
    await leave();
    expect(isCovered()).toBe(true);
    expect(coverSays()).toEqual([LEFT_TITLE, LEFT_TEXT]);              // the set-up's: unchanged (N2402)
    expect(screen.getByText(KEY.secret)).toBeInTheDocument();        // a pagehide drops nothing (N2310)
    await comeBack();
    await waitFor(() => expect(screen.queryByText(KEY.secret)).toBeNull());
    expect(isCovered()).toBe(true);
    // (the focus: on the cover's heading at the return - away.test.js; the screen drawn under the cover afterwards
    // cannot take it in a browser - a hidden heading takes no focus - which jsdom, with no style, does not know)
    expect(startAgain()).toHaveBeenCalledTimes(1);
  });

  test("\"Save your recovery codes\" at a sign-in: the codes gone at the return, never uncovered", async () => {
    const user = await atSetUp({ "POST /api/v1/auth/totp/confirm": { body: { ...PROFILE, recovery_codes: CODES } },
                                 [SESSION]: { body: PROFILE } });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await screen.findByText(CODES[0]);
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByText(CODES[0])).toBeNull());
    expect(isCovered()).toBe(true);
    expect(coverSays()).toEqual([LEFT_TITLE, LEFT_CODES]);
    startAgain();
  });

  test("an account link's page, a password typed: the page and the password gone at the return, never uncovered",
    async () => {
      window.history.replaceState(null, "", "/");
      fakeServer({ "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
        organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } },
        "GET /api/v1/setup/status": { body: { needed: false } } });          // the console's start, drawn under it
      const user = userEvent.setup();
      render(<App initialLink="violet-harbor-ceramic-47" />);
      await user.type(await screen.findByLabelText("New password"), "a long passphrase here");
      await leave();
      expect(coverSays()).toEqual([LEFT_TITLE, LEFT_LINK]);
      await comeBack();
      expect(coverSays()).toEqual([LEFT_TITLE, LEFT_LINK]);            // kept once its page has gone
      await waitFor(() => expect(screen.queryByLabelText("New password")).toBeNull());
      expect(document.body.innerHTML).not.toContain("a long passphrase here");
      expect(isCovered()).toBe(true);
      startAgain();
    });
});

test("N2409 (F59r-5): a link pasted into a page left for good is not lost - the page loads afresh with the link still "
  + "in the address (its own page shows there); nothing drawn under the cover, nothing kept in storage", async () => {
  window.history.replaceState(null, "", "/");
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } },
    [LOGIN]: { body: { next: "set_up", expires_at: inMinutes(5), email: "op@example.test" } },
    "POST /api/v1/auth/totp/start": { body: KEY },
    "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
      organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } });
  const user = userEvent.setup();
  render(<App />);
  await user.type(await screen.findByLabelText("Email"), "op@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByText(KEY.secret);
  await leave();
  await comeBack();                                                   // "This page was left"
  window.history.pushState(null, "", "/#link=violet-harbor-ceramic-47");
  const reload = vi.fn();
  vi.stubGlobal("location", { ...window.location, reload });
  await act(async () => {
    window.dispatchEvent(new PopStateEvent("popstate", { state: null }));
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  vi.unstubAllGlobals();
  expect(reload).toHaveBeenCalledTimes(1);                            // loaded afresh, once ...
  expect(window.location.hash).toBe("#link=violet-harbor-ceramic-47");   // ... the link kept in the address
  expect(screen.queryByRole("heading", { name: "Accept your invitation" })).toBeNull();
  expect(JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage })).not.toContain("violet");
  expect(isCovered()).toBe(true);
  expect(coverSays()).toEqual([LEFT_TITLE, LEFT_TEXT]);
  window.history.replaceState(null, "", "/");
});

describe("a signed-in screen: the value dropped at the return, a line says so - the rest uncovered by the 200", () => {
  test("Account > new recovery codes: gone, the line, the hold over - a tab opens again", async () => {
    signIn({ role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null });
    const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"]
      .map((p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not here" } }])),
      "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 10 } },
      "POST /api/v1/auth/two-step/recovery-codes": { body: { recovery_codes: CODES } } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
    await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await user.click(screen.getByRole("button", { name: "Make new codes" }));
    await screen.findByText(CODES[0]);
    await leave();
    const held = deferred();
    server.on(SESSION, () => held.promise);
    await comeBack();
    await waitFor(() => expect(screen.queryByText(CODES[0])).toBeNull());
    expect(isCovered()).toBe(true);
    expect(screen.getByText(`${ONCE} If you did not save them, make new recovery codes.`)).toBeInTheDocument();
    await act(async () => { held.resolve({ body: { role: "operator", tenant_id: "t1", email: "op@example.test",
      department_scope: null, signed_in_until: inMinutes(480), idle_until: inMinutes(30), now: inMinutes(0) } }); });
    await waitFor(() => expect(isCovered()).toBe(false));
    // F58r-1: the focus sat in what was dropped (the codes' heading): the line where they were takes it - heard
    expect(screen.getByText(`${ONCE} If you did not save them, make new recovery codes.`)).toHaveFocus();
    await user.click(within(sections()).getByRole("link", { name: "Overview" }));     // the hold is over
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
  });

  test("N2407 (B8-LA1-2): Account > new recovery codes with the focus left OUTSIDE them - the rail's Account link, or "
    + "\"I have saved them\": the line takes it at the 200 all the same", async () => {
    signIn({ role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null });
    const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"]
      .map((p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not here" } }])),
      "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 10 } },
      "POST /api/v1/auth/two-step/recovery-codes": { body: { recovery_codes: CODES } } });
    render(<App />);
    const user = userEvent.setup();
    const line = `${ONCE} If you did not save them, make new recovery codes.`;
    const answered = () => ({ body: { role: "operator", tenant_id: "t1", email: "op@example.test",
      department_scope: null, signed_in_until: inMinutes(480), idle_until: inMinutes(30), now: inMinutes(0) } });
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    for (const focused of [() => within(accountBlock()).getByRole("link", { name: "Account" }),
                           () => screen.getByRole("button", { name: "I have saved them" })]) {
      await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
      await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
      await user.click(screen.getByRole("button", { name: "Make new codes" }));
      await screen.findByText(CODES[0]);
      focused().focus();
      await leave();
      const held = deferred();
      server.on(SESSION, () => held.promise);
      await comeBack();
      await waitFor(() => expect(screen.queryByText(CODES[0])).toBeNull());
      await act(async () => { held.resolve(answered()); });
      await waitFor(() => expect(isCovered()).toBe(false));
      expect(screen.getByText(line)).toHaveFocus();
    }
  });

  test("Account > another authenticator app: the new app's key gone, the line", async () => {
    signIn({ role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null });
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"]
      .map((p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not here" } }])),
      "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 10 } },
      "POST /api/v1/auth/two-step/replace/start": { body: { ...KEY, until: inMinutes(30) } } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Change authenticator app" }));
    await user.type(screen.getByLabelText("Code from your current authenticator app, or a recovery code"), "123456");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByText(KEY.secret);
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByText(KEY.secret)).toBeNull());
    expect(screen.getByText(`${ONCE} Change authenticator app again to get a new key.`)).toBeInTheDocument();
    await waitFor(() => expect(isCovered()).toBe(false));                // the 200 (the stored account's)
    expect(screen.getByText(`${ONCE} Change authenticator app again to get a new key.`)).toHaveFocus();   // F58r-1
  });

  test("Manage > Integration, a value just made: gone from its row and the snippet, the row's line", async () => {
    const M = "/api/v1/tenants/t1/manage";
    const NEVER = () => new Promise(() => {});
    fakeServer({ [`GET ${M}/integration`]: { body: { tenant_id: "t1", webhook_url: "http://api.test/w",
      beacon_url: "http://api.test/b?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
      portal_service_token_set: true } }, [`GET ${M}/integration/status`]: NEVER,
      [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
      [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
      [`POST ${M}/integration/rotate`]: { body: { tenant_id: "t1", field: "ingest_token", value: "tok-made-1" } } });
    const user = userEvent.setup();
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    const row = (await screen.findByText("Beacon ingest token")).closest(".int-row");
    await user.click(within(row).getByRole("button", { name: "Rotate Beacon ingest token" }));
    await answerSecret(user, "Beacon ingest token");
    await within(row).findByText("tok-made-1");
    vi.unstubAllGlobals();
    const { showingAccount } = await import("./away.js");
    showingAccount(true);                                           // App says so for a signed-in tab
    within(row).getByRole("button", { name: "Copy Beacon ingest token" }).focus();      // in what is dropped
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByText("tok-made-1")).toBeNull());
    expect(document.body.innerHTML).not.toContain("tok-made-1");
    expect(within(row).getByText(`${ONCE} If you did not copy it, rotate it to get a new one.`)).toBeInTheDocument();
    await act(async () => { uncover(awayNumber()); });              // the server's 200 (App's watch asks it)
    // F58r-1: the row's line describes its button - the button takes the focus, the line heard with it
    const rotate = within(row).getByRole("button", { name: "Rotate Beacon ingest token" });
    expect(rotate).toHaveFocus();
    expect(rotate).toHaveAccessibleDescription(`${ONCE} If you did not copy it, rotate it to get a new one.`);
    showingAccount(false);
  });

  test("N2407: Integration - a value made, the focus on ANOTHER row's button: the dropped row's button takes it",
    async () => {
      const M = "/api/v1/tenants/t1/manage";
      const NEVER = () => new Promise(() => {});
      fakeServer({ [`GET ${M}/integration`]: { body: { tenant_id: "t1", webhook_url: "http://api.test/w",
        beacon_url: "http://api.test/b?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
        portal_service_token_set: true } }, [`GET ${M}/integration/status`]: NEVER,
        [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
        [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
        [`POST ${M}/integration/rotate`]: { body: { tenant_id: "t1", field: "ingest_token", value: "tok-made-2" } } });
      const user = userEvent.setup();
      render(<main><Integration tenantId="t1" role="org_admin" /></main>);
      const row = (await screen.findByText("Beacon ingest token")).closest(".int-row");
      await user.click(within(row).getByRole("button", { name: "Rotate Beacon ingest token" }));
      await answerSecret(user, "Beacon ingest token");
      await within(row).findByText("tok-made-2");
      vi.unstubAllGlobals();
      const { showingAccount } = await import("./away.js");
      showingAccount(true);
      screen.getByRole("button", { name: "Rotate Webhook signing secret" }).focus();     // not dropped
      await leave();
      await comeBack();
      await waitFor(() => expect(screen.queryByText("tok-made-2")).toBeNull());
      await act(async () => { uncover(awayNumber()); });
      expect(within(row).getByRole("button", { name: "Rotate Beacon ingest token" })).toHaveFocus();
      showingAccount(false);
    });

  test("a service token just made: gone, the panel's line", async () => {
    const TOKENS = "/api/v1/tenants/t1/manage/service-tokens";
    const SECRET = "pa_svc_" + "B".repeat(43);
    fakeServer({ [`GET ${TOKENS}`]: { body: [] }, [`POST ${TOKENS}`]: { status: 201, body: { id: "st9",
      name: "Recompute job", scopes: ["scores:recompute"], expires_at: "2027-10-09T09:00:00Z", token: SECRET } } });
    const user = userEvent.setup();
    render(<ServiceTokensPanel tenantId="t1" />);
    await screen.findByText("No service tokens yet.");
    await user.click(screen.getByRole("button", { name: "+ New token" }));
    await user.type(screen.getByLabelText("Name"), "Recompute job");
    await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await waitFor(() => expect(screen.getByLabelText("New service token")).toHaveValue(SECRET));
    const { showingAccount } = await import("./away.js");
    showingAccount(true);
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByLabelText("New service token")).toBeNull());
    expect(document.body.innerHTML).not.toContain(SECRET);
    expect(screen.getByText(`${ONCE} If you did not copy it, revoke it below and make a new token.`))
      .toBeInTheDocument();
    await act(async () => { uncover(awayNumber()); });              // the server's 200 (App's watch asks it)
    // F58r-1: the focus sat in the token's field, dropped: the panel's line takes it
    expect(screen.getByText(`${ONCE} If you did not copy it, revoke it below and make a new token.`)).toHaveFocus();
    showingAccount(false);
  });

  test("N2407: a service token made, the focus OUTSIDE the panel (the page's header): the panel's line takes it",
    async () => {
      const TOKENS = "/api/v1/tenants/t1/manage/service-tokens";
      const SECRET = "pa_svc_" + "D".repeat(43);
      fakeServer({ [`GET ${TOKENS}`]: { body: [] }, [`POST ${TOKENS}`]: { status: 201, body: { id: "st8",
        name: "Recompute job", scopes: ["scores:recompute"], expires_at: "2027-10-09T09:00:00Z", token: SECRET } } });
      const user = userEvent.setup();
      render(<><button type="button">Menu</button><ServiceTokensPanel tenantId="t1" /></>);
      await screen.findByText("No service tokens yet.");
      await user.click(screen.getByRole("button", { name: "+ New token" }));
      await user.type(screen.getByLabelText("Name"), "Recompute job");
      await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
      await typeOwnCode(user);
      await user.click(screen.getByRole("button", { name: "Make token" }));
      await waitFor(() => expect(screen.getByLabelText("New service token")).toHaveValue(SECRET));
      const { showingAccount } = await import("./away.js");
      showingAccount(true);
      screen.getByRole("button", { name: "Menu" }).focus();
      await leave();
      await comeBack();
      await waitFor(() => expect(screen.queryByLabelText("New service token")).toBeNull());
      await act(async () => { uncover(awayNumber()); });
      expect(screen.getByText(`${ONCE} If you did not copy it, revoke it below and make a new token.`)).toHaveFocus();
      showingAccount(false);
    });

  test("F58r-1: two values dropped at once - a value of a row and a service token: the first in the page's order "
    + "takes the focus (the row's button)", async () => {
    const M = "/api/v1/tenants/t1/manage";
    const NEVER = () => new Promise(() => {});
    const SECRET = "pa_svc_" + "C".repeat(43);
    fakeServer({ [`GET ${M}/integration`]: { body: { tenant_id: "t1", webhook_url: "http://api.test/w",
      beacon_url: "http://api.test/b?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
      portal_service_token_set: true } }, [`GET ${M}/integration/status`]: NEVER,
      [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
      [`GET ${M}/service-tokens`]: { body: [] }, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
      [`POST ${M}/service-tokens`]: { status: 201, body: { id: "st9", name: "Recompute job",
        scopes: ["scores:recompute"], expires_at: "2027-10-09T09:00:00Z", token: SECRET } },
      [`POST ${M}/integration/rotate`]: { body: { tenant_id: "t1", field: "portal_service_token", value: "pst-1" } } });
    const user = userEvent.setup();
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    await user.click(await screen.findByRole("button", { name: "+ New token" }));      // made first ...
    await user.type(screen.getByLabelText("Name"), "Recompute job");
    await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await waitFor(() => expect(screen.getByLabelText("New service token")).toHaveValue(SECRET));
    const row = screen.getByText("Portal service token").closest(".int-row");     // ... rotated second, above it
    await user.click(within(row).getByRole("button", { name: "Rotate Portal service token" }));
    await answerSecret(user, "Portal service token");
    await within(row).findByText("pst-1");
    vi.unstubAllGlobals();
    const { showingAccount } = await import("./away.js");
    showingAccount(true);
    screen.getByLabelText("New service token").focus();
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByLabelText("New service token")).toBeNull());
    await act(async () => { uncover(awayNumber()); });
    expect(within(row).getByRole("button", { name: "Rotate Portal service token" })).toHaveFocus();
    showingAccount(false);
  });
});
