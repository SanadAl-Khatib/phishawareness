// Phase 8, the manager's N2408 (the security review's S59-1, the fronts' F59r-4) and N2412 (S59-2): a "Finish setting
// up" answered after its page was left for good - covered for good at `pagehide` (also one that led nowhere) or dropped
// at a return - is never taken: nothing is drawn (no recovery code in the page), the browser's new session for that
// account is signed out at once, quietly, AS THAT ACCOUNT (the set-up's own address - never another tab's stored
// profile, which stays), and the cover says what is true. Refused or unanswered: the cover says the browser is still
// signed in to it, and the sign-out is tried again - only while the browser's session is still the one that answer set.
// N2418 (the security review's S59b-1): the same for the codes a TIMELY yes showed at a sign-in ("Save your recovery
// codes"), left for good: when they are dropped at the return, the session that yes set is signed out at once, quietly,
// as that account, with the same tries; refused or unanswered, the cover says so in its own words (C20's N2600). A
// pagehide that led nowhere drops nothing and signs nothing out; "Start again" there drops them first - the sign-out
// goes before the page loads afresh.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { LEFT_TEXT, LEFT_TITLE, installAway, isCovered } from "./away.js";
import Entrance from "./components/Entrance.jsx";
import { LOGIN, deferred, fakeServer, inMinutes } from "./test/server.js";

installAway();
const CONFIRM = "POST /api/v1/auth/totp/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
const PROFILE = { role: "operator", tenant_id: "t1", email: "op.set+up@example.test", department_scope: null,
                  signed_in_until: "2026-10-11T04:00:00+00:00" };
const OTHER = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
// N2412 - the manager's words
const SIGNED_OUT = "It is not shown again after you have left it. Two-step sign-in was set up, but its recovery codes "
  + "were never shown: sign in again and make new ones under Account.";
// ... and its sign-out refused or unanswered (C19's N2500)
const STILL_IN = "It is not shown again after you have left it. Two-step sign-in was set up, but its recovery codes "
  + "were never shown, and signing it out again did not work: this browser is still signed in to that account. Sign "
  + "in again, make new ones under Account, then sign out.";
// the codes at a sign-in, left (N2402's words) - and their sign-out refused or unanswered (C20's N2600)
const CODES_LEFT = "It is not shown again after you have left it. If you did not save your recovery codes, start "
  + "again and make new ones under Account.";
const CODES_STILL_IN = "It is not shown again after you have left it. Signing that account out did not work: this "
  + "browser is still signed in to it. Sign in again, make new recovery codes under Account if you did not save yours, "
  + "then sign out.";
const page = (type) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: true });
  return e;
};
const leave = () => act(async () => { window.dispatchEvent(page("pagehide")); });
const comeBack = () => act(async () => { window.dispatchEvent(page("pageshow")); });
const cover = () => document.querySelector(".away-cover");
const coverSays = () => [cover().querySelector("h1").textContent, cover().querySelector("[role=status]").textContent];
const yes = () => ({ body: { ...PROFILE, recovery_codes: CODES } });
// the session that answer sets in the browser: its CSRF value, readable as the console reads it
const sessionSet = (value) => { document.cookie = `pa_csrf=${value}; path=/`; };
afterEach(() => {
  vi.useRealTimers();
  document.cookie = "pa_csrf=; path=/; max-age=0";
});

// at "Finish setting up", its answer held: what the test leaves it to
async function finishing(routes = {}, Shown = () => <Entrance onSession={onSession} />) {
  const held = deferred();
  const server = fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } },
    [LOGIN]: { body: { next: "set_up", expires_at: inMinutes(5), email: PROFILE.email } },
    "POST /api/v1/auth/totp/start": { body: KEY }, [CONFIRM]: () => held.promise, [LOGOUT]: { status: 204 },
    ...routes });
  const user = userEvent.setup();
  render(<Shown />);
  await user.type(await screen.findByLabelText("Email"), PROFILE.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByText(KEY.secret);
  await user.type(screen.getByLabelText("Code the app shows"), "123456");
  await user.click(screen.getByRole("button", { name: "Finish setting up" }));
  await waitFor(() => expect(server.sent(CONFIRM)).toHaveLength(1));
  return { server, held, user };
}
const onSession = vi.fn();
function signedOutAs(request) {
  expect(request.headers["X-Console-As"]).toBe(encodeURIComponent(PROFILE.email));     // THAT account, named
  expect(request.headers["X-CSRF-Token"]).toBe("set-up-session");                     // ... its session's proof
}

describe("a set-up's yes after its page was left for good: never taken - signed out as that account (N2408)", () => {
  test("a pagehide that led nowhere (a phone's app switch): no codes drawn, signed out at once as the set-up's "
    + "account - another tab's stored profile stays; the cover says what is true (N2412)", async () => {
    const { server, held } = await finishing();
    localStorage.setItem("phish_session", JSON.stringify(OTHER));    // another tab signed in meanwhile
    await leave();                                                    // no pageshow: the page still runs
    expect(coverSays()).toEqual([LEFT_TITLE, LEFT_TEXT]);
    sessionSet("set-up-session");
    await act(async () => { held.resolve(yes()); });
    await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
    signedOutAs(server.sent(LOGOUT)[0]);
    await waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, SIGNED_OUT]));
    expect(document.body.textContent).not.toContain(CODES[0]);
    expect(screen.queryByText("Save your recovery codes")).toBeNull();
    expect(screen.queryByText(KEY.secret)).toBeNull();                // the key - the account's now - goes too
    expect(onSession).not.toHaveBeenCalled();
    expect(JSON.parse(localStorage.getItem("phish_session")).email).toBe(OTHER.email);
    expect(isCovered()).toBe(true);
    localStorage.clear();
  });

  test("a real return (the set-up dropped), then the yes: the same - and its sentence heard once, by the cover's own "
    + "line (the heading's description does not say it too)", async () => {
    const { server, held } = await finishing();
    await leave();
    await comeBack();
    await waitFor(() => expect(screen.queryByText(KEY.secret)).toBeNull());
    const status = cover().querySelector("[role=status]");
    const changes = [];
    const observer = new MutationObserver(() => changes.push(status.textContent));
    observer.observe(status, { childList: true, characterData: true, subtree: true });
    sessionSet("set-up-session");
    await act(async () => { held.resolve(yes()); });
    await waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, SIGNED_OUT]));
    observer.disconnect();
    expect(changes).toEqual([SIGNED_OUT]);
    expect(cover().querySelector("h1")).toHaveAccessibleDescription("");
    expect(server.sent(LOGOUT)).toHaveLength(1);
    signedOutAs(server.sent(LOGOUT)[0]);
    expect(document.body.textContent).not.toContain(CODES[0]);
    expect(isCovered()).toBe(true);
  });

  test("its sign-out refused: the cover says the browser is still signed in to it - tried again 10 s later, as that "
    + "account; through, the cover says so", async () => {
    const { server, held } = await finishing({ [LOGOUT]: [{ status: 503, body: { detail: "Busy" },
      headers: { "Retry-After": "1" } }, { status: 204 }] });
    await leave();
    sessionSet("set-up-session");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await act(async () => { held.resolve(yes()); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, STILL_IN]));
    expect(server.sent(LOGOUT)).toHaveLength(1);
    await act(async () => { vi.advanceTimersByTime(9_000); });
    expect(server.sent(LOGOUT)).toHaveLength(1);
    await act(async () => { vi.advanceTimersByTime(1_000); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, SIGNED_OUT]));
    expect(server.sent(LOGOUT)).toHaveLength(2);
    signedOutAs(server.sent(LOGOUT)[1]);
    expect(document.body.textContent).not.toContain(CODES[0]);
  });

  test("tried again only while the browser's session is still the one that answer set - another sign-in since: "
    + "nothing sent", async () => {
    const { server, held } = await finishing({ [LOGOUT]: { status: 503, body: { detail: "Busy" } } });
    await leave();
    sessionSet("set-up-session");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await act(async () => { held.resolve(yes()); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, STILL_IN]));
    sessionSet("a-newer-session");                                   // the browser's session is another one now
    await act(async () => { vi.advanceTimersByTime(10_000); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, SIGNED_OUT]));
    expect(server.sent(LOGOUT)).toHaveLength(1);
  });

  test("refused as another account's session (409): the browser is another account's now - nothing of it stands here, "
    + "nothing tried again", async () => {
    const { server, held } = await finishing({ [LOGOUT]: { status: 409, body: { detail: "Another account",
      code: "other_account" } } });
    await leave();
    sessionSet("set-up-session");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await act(async () => { held.resolve(yes()); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, SIGNED_OUT]));
    await act(async () => { vi.advanceTimersByTime(60_000); });
    expect(server.sent(LOGOUT)).toHaveLength(1);
  });

  test("an account link's page took the tab while the yes was on its way: not taken either - signed out as that "
    + "account, nothing drawn", async () => {
    window.history.replaceState(null, "", "/");
    const { server, held } = await finishing({ "POST /api/v1/account/link/inspect": { body: { purpose: "invite",
      email: "new.person@example.test", organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } },
    () => <App />);
    await act(async () => {
      window.history.pushState(null, "", "/#link=violet-harbor-ceramic-47");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    await screen.findByRole("heading", { name: "Accept your invitation" });
    sessionSet("set-up-session");
    await act(async () => { held.resolve(yes()); });
    await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
    signedOutAs(server.sent(LOGOUT)[0]);
    expect(screen.getByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(CODES[0]);
    expect(localStorage.getItem("phish_session")).toBeNull();
    expect(within(document.body).queryByText("Save your recovery codes")).toBeNull();
  });
});

describe("the codes a timely yes showed at a sign-in, left for good: the session that yes set is signed out when they "
  + "are dropped at the return (N2418)", () => {
  // a yes in time: the codes are shown - its answer sets the browser's session (its CSRF value) as it comes
  const inTime = (value = "set-up-session") => () => {
    sessionSet(value);
    return yes();
  };
  const status = () => cover().querySelector("[role=status]");

  test("a real return: the codes dropped, and signed out at once as that account with that answer's proof - another "
    + "tab's stored profile stays; the cover keeps its sentence", async () => {
    const { server } = await finishing({ [CONFIRM]: inTime() });
    await screen.findByText(CODES[0]);
    localStorage.setItem("phish_session", JSON.stringify(OTHER));    // another tab's account, stored meanwhile
    await leave();
    expect(coverSays()).toEqual([LEFT_TITLE, CODES_LEFT]);
    expect(server.sent(LOGOUT)).toHaveLength(0);                     // a pagehide signs nothing out
    await comeBack();
    await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
    signedOutAs(server.sent(LOGOUT)[0]);
    expect(screen.queryByText(CODES[0])).toBeNull();
    expect(coverSays()).toEqual([LEFT_TITLE, CODES_LEFT]);
    expect(onSession).not.toHaveBeenCalled();
    expect(JSON.parse(localStorage.getItem("phish_session")).email).toBe(OTHER.email);
    expect(isCovered()).toBe(true);
    localStorage.clear();
  });

  test("its sign-out refused: the cover says the browser is still signed in to that account, heard once - tried "
    + "again 10 s later, as that account; through, the cover's sentence is the codes' again", async () => {
    const { server } = await finishing({ [CONFIRM]: inTime(), [LOGOUT]: [{ status: 503, body: { detail: "Busy" },
      headers: { "Retry-After": "1" } }, { status: 204 }] });
    await screen.findByText(CODES[0]);
    await leave();
    const changes = [];
    const observer = new MutationObserver(() => changes.push(status().textContent));
    observer.observe(status(), { childList: true, characterData: true, subtree: true });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await comeBack();
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, CODES_STILL_IN]));
    expect(cover().querySelector("h1")).toHaveAccessibleDescription("");
    expect(server.sent(LOGOUT)).toHaveLength(1);
    await act(async () => { vi.advanceTimersByTime(9_000); });
    expect(server.sent(LOGOUT)).toHaveLength(1);
    await act(async () => { vi.advanceTimersByTime(1_000); });
    await vi.waitFor(() => expect(coverSays()).toEqual([LEFT_TITLE, CODES_LEFT]));
    observer.disconnect();
    expect(changes).toEqual([CODES_STILL_IN, CODES_LEFT]);
    expect(server.sent(LOGOUT)).toHaveLength(2);
    signedOutAs(server.sent(LOGOUT)[1]);
    expect(document.body.textContent).not.toContain(CODES[0]);
  });

  test("the browser's session is another one by the return (a sign-in since): nothing is sent - none of that answer's "
    + "stands here; the sentence stays", async () => {
    const { server } = await finishing({ [CONFIRM]: inTime() });
    await screen.findByText(CODES[0]);
    await leave();
    sessionSet("a-newer-session");
    await comeBack();
    await waitFor(() => expect(screen.queryByText(CODES[0])).toBeNull());
    await act(async () => { await Promise.resolve(); });
    expect(server.sent(LOGOUT)).toHaveLength(0);
    expect(coverSays()).toEqual([LEFT_TITLE, CODES_LEFT]);
  });

  test("a pagehide that led nowhere drops nothing and signs nothing out; \"Start again\" there drops the codes first - "
    + "their sign-out is sent before the page loads afresh", async () => {
    const { server } = await finishing({ [CONFIRM]: inTime() });
    await screen.findByText(CODES[0]);
    await leave();                                                    // no pageshow: the page still runs
    await act(async () => { await Promise.resolve(); });
    expect(server.sent(LOGOUT)).toHaveLength(0);
    expect(screen.getByText(CODES[0])).toBeInTheDocument();          // (hidden under the cover)
    let sentAtLoad = null;
    const reload = vi.fn(() => { sentAtLoad = server.sent(LOGOUT).length; });
    vi.stubGlobal("location", { ...window.location, reload });
    await act(async () => { within(cover()).getByRole("button", { name: "Start again" }).click(); });
    vi.unstubAllGlobals();
    expect(reload).toHaveBeenCalledTimes(1);
    expect(sentAtLoad).toBe(1);                                       // sent before the load
    signedOutAs(server.sent(LOGOUT)[0]);
    expect(isCovered()).toBe(true);
  });
});
