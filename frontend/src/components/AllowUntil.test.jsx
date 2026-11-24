// "Allow until" on the administrators' "To review" list (Phase 7b, N191,
// N212-N214; step 8 item 3): on a sign-in Block stopped, an administrator lets
// the person sign in from outside the trusted countries until a date - from
// the countries that were outside (preselected), chosen ones (1 to 30, found by
// name or code) or all countries (with the administrator's own code). Each
// entry says where its network was - the registries' answer, and the lookup
// service's when it differs (with IPinfo's credit line) - and carries its
// active allowances, each with Remove (asked first). The entries an allowance
// is active on have a list of their own. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import CountryPicker from "./CountryPicker.jsx";
import ReviewList from "./ReviewList.jsx";
import { allowUntil, confirmNetwork, pendingQuestion, setSession } from "../api.js";
import { NAMES } from "../countryNames.js";
import { checkedAgain } from "../twoStep.js";
import { fakeServer, signIn } from "../test/server.js";

const LIST = "GET /api/v1/review";
const ALLOW = (id) => `POST /api/v1/review/${id}/allow`;
const REMOVE = (id) => `POST /api/v1/review/allowances/${id}/remove`;
const AT = "2026-11-18T08:15:00Z";
const UNTIL = "2026-11-25T23:00:00Z";
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const FR = { code: "FR", name: "France (FR)" };
const entry = (id, extra = {}) => ({
  id, account: "ana@example.test", role: "operator", organisation: "Contoso", kind: "blocked_country", high: true,
  app: "console", browser: "Firefox", network: "3.200.1.0/24", at: AT, count: 1, reviewed_at: null,
  reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const BLOCKED = entry("e1");
const COPIED = entry("e2", { account: "ben@example.test", kind: "copied_device",
                             country: { files: FR, lookup: null, outside: [] } });
const LISTED = { id: "a1", scope: "listed", countries: ["US", "CA"], until: UNTIL, granted_by: "boss@example.test" };
const ANY = { id: "a2", scope: "any", countries: null, until: UNTIL, granted_by: "boss@example.test" };
const ALLOWED_ONE = entry("e1", { reviewed_at: AT, reviewed_by: "boss@example.test", allowances: [LISTED] });
const answer = (...entries) => ({ body: { entries } });
const ALLOWED = { body: { status: "allowed", allowance: LISTED } };
const ALLOWED_SAID = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const REMOVED_SAID = "Removed. From the next sign-in or request it lets nothing through; the person is told.";
const OWN = "Nobody approves their own sign-in - another administrator must.";
const BAD_DATE = "Pick a date from today to 30 days from now, by your organisation's own days.";
const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED_SAID = "Too many wrong codes for this account - codes are not checked again for a while.";
const LOCK_UNTIL = "2026-11-18T09:15:00Z";
const GONE = "No such entry waits for your review.";
const NO_ALLOWANCE = "No such allowance is active for an account you review.";
const TITLE = "Allow sign-ins from outside the trusted countries?";
const CODE_FIELD = "Your code from your authenticator app";

// the date `n` days from today, as a date field holds it - by the organisation's days: these entries name no time
// zone, so UTC's (review FX66, N507 - not the viewer's)
const day = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);
// The Date is set to midday UTC and runs on from there, as AllowedUntilDay.test.jsx sets it (review FX96, RF2-8
// (a)): the dialog takes its today when it opens and `day` reads the clock when an assertion runs - on the real
// clock, 00:00 UTC (03:00 in Amman) passing between the two made them a day apart. A sentence built before the
// tests run (a test.each table) is built for that moment too.
const NOW = new Date("2026-11-18T12:00:00Z");
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
});
afterEach(() => { vi.useRealTimers(); });

function list(routes = {}) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [LIST]: answer(BLOCKED, COPIED), ...routes });
  render(<ReviewList role="org_admin" />);
  return { server, user: userEvent.setup() };
}
const rowOf = async (account) => (await screen.findByText(account)).closest("li");
const statusRegion = () => screen.getAllByRole("status")[0];
const alertRegion = () => screen.getAllByRole("alert")[0];
async function openAllow(user, account = "ana@example.test") {
  await user.click(within(await rowOf(account)).getByRole("button", { name: "Allow until" }));
  return screen.getByRole("dialog", { name: TITLE });
}

describe("where an entry's network was", () => {
  test("a stopped sign-in says where it came from and what was outside - with Allow until; others have none",
    async () => {
      list();
      const row = await rowOf("ana@example.test");
      expect(row).toHaveTextContent("Stopped: a sign-in from outside the trusted countries");
      expect(row).toHaveTextContent("Where: United States (US).");
      expect(row).toHaveTextContent("Outside the trusted countries: United States (US).");
      expect(within(row).getByRole("button", { name: "Allow until" })).toBeInTheDocument();
      const ben = await rowOf("ben@example.test");
      expect(ben).toHaveTextContent("Where: France (FR).");
      expect(within(ben).queryByRole("button", { name: "Allow until" })).toBeNull();
      expect(screen.queryByText(/powered by/)).toBeNull();          // no lookup answer shown: no credit
    });

  test("the lookup service's answer, when it differs, is said - with IPinfo's credit line", async () => {
    const none = { code: "none", name: "none" };            // the lookup service named no country
    list({ [LIST]: answer(entry("e3", { kind: "outside_country", country: { files: US, lookup: CA, outside: [US, CA] } }),
                          entry("e4", { account: "cy@example.test", country: { files: US, lookup: US, outside: [US] } }),
                          entry("e5", { account: "di@example.test", country: { files: US, lookup: none, outside: [US] } }))
    });
    const row = await rowOf("ana@example.test");
    expect(row).toHaveTextContent("Signed in from outside the trusted countries");
    expect(row).toHaveTextContent(
      "Where: registered in United States (US); the lookup service places it in Canada (CA).");
    expect(row).toHaveTextContent("Outside the trusted countries: United States (US) and Canada (CA).");
    expect(await rowOf("cy@example.test")).toHaveTextContent("Where: United States (US).");   // the same: said once
    expect(await rowOf("di@example.test")).toHaveTextContent("Where: United States (US).");   // no country: not said
    const credit = screen.getByText((_, el) => el?.tagName === "P"
      && el.textContent === "IP address data is powered by IPinfo");
    expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io");
  });
});

describe("Allow until", () => {
  test("these countries only, preselected: allowed to the default date, 7 days on - one step", async () => {
    const { server, user } = list({ [LIST]: [answer(BLOCKED, COPIED), answer(COPIED)], [ALLOW("e1")]: ALLOWED });
    const dialog = await openAllow(user);
    expect(within(dialog).getByRole("radio", { name: "These countries only: United States (US)" })).toBeChecked();
    const date = within(dialog).getByLabelText("Until the end of");
    expect(date).toHaveValue(day(7));
    expect([date.min, date.max]).toEqual([day(0), day(30)]);
    expect(within(dialog).queryByLabelText(CODE_FIELD)).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(statusRegion()).toHaveTextContent(ALLOWED_SAID));
    expect(server.sent(ALLOW("e1")).map((r) => r.json())).toEqual([{ scope: "these", until: day(7) }]);
    expect(server.sent(ALLOW("e1"))[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(LIST)).toHaveLength(2);                      // the list is read again
  });

  test("chosen countries: the stopped ones ticked already, more found by name or code", async () => {
    const { server, user } = list({ [ALLOW("e1")]: ALLOWED });
    const dialog = await openAllow(user);
    await user.click(within(dialog).getByRole("radio", { name: "Chosen countries" }));
    expect(within(dialog).getByRole("checkbox", { name: "United States (US)" })).toBeChecked();
    const search = within(dialog).getByLabelText("Find a country by name or code");
    await user.type(search, "can");
    await user.click(within(dialog).getByRole("checkbox", { name: "Canada (CA)" }));
    expect(search).toHaveFocus();                                  // back to the search, for the next one
    await user.clear(search);
    expect(within(dialog).getByRole("checkbox", { name: "Canada (CA)" })).toBeChecked();      // listed above now
    await user.type(within(dialog).getByLabelText("Find a country by name or code"), "jo");
    await user.click(within(dialog).getByRole("checkbox", { name: "Jordan (JO)" }));
    expect(within(dialog).getByText("3 chosen - at most 30.")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(server.sent(ALLOW("e1"))).toHaveLength(1));
    expect(server.sent(ALLOW("e1"))[0].json()).toEqual({ scope: "chosen", countries: ["US", "CA", "JO"],
                                                         until: day(7) });
  });

  test("an unknown country cannot be chosen: these countries only covers it", async () => {
    const unknown = { code: "unknown", name: "an unknown country" };
    const { user } = list({ [LIST]: answer(entry("e1", { country: { files: unknown, lookup: null, outside: [unknown] } })) });
    const dialog = await openAllow(user);
    expect(within(dialog).getByRole("radio", { name: "These countries only: an unknown country" })).toBeChecked();
    await user.click(within(dialog).getByRole("radio", { name: "Chosen countries" }));
    expect(within(dialog).queryAllByRole("checkbox")).toEqual([]);
    expect(within(dialog).getByText("0 chosen - at most 30.")).toBeInTheDocument();
  });

  test("chosen countries with none ticked: nothing is sent - the dialog says why", async () => {
    const { server, user } = list();
    const dialog = await openAllow(user);
    await user.click(within(dialog).getByRole("radio", { name: "Chosen countries" }));
    await user.click(within(dialog).getByRole("checkbox", { name: "United States (US)" }));
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Choose at least one country.");
    expect(server.sent(ALLOW("e1"))).toHaveLength(0);
  });

  test("all countries needs YOUR code - the field shows only then; a wrong code is said, the field emptied",
    async () => {
      const wrong = { status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } };
      const { server, user } = list({ [ALLOW("e1")]: [wrong, ALLOWED] });
      const dialog = await openAllow(user);
      await user.click(within(dialog).getByRole("radio", { name: "All countries" }));
      const code = within(dialog).getByLabelText(CODE_FIELD);
      await user.clear(within(dialog).getByLabelText("Until the end of"));
      await user.type(within(dialog).getByLabelText("Until the end of"), day(3));
      await user.type(within(dialog).getByLabelText("Note (optional)"), "Travelling to Canada");
      await user.type(code, "123456");
      await user.click(within(dialog).getByRole("button", { name: "Allow" }));
      await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent(WRONG_SAID));
      expect(code).toHaveValue("");
      await user.type(code, "654321");
      await user.click(within(dialog).getByRole("button", { name: "Allow" }));
      await waitFor(() => expect(statusRegion()).toHaveTextContent(ALLOWED_SAID));
      expect(server.sent(ALLOW("e1")).map((r) => r.json())[1]).toEqual(
        { scope: "any", until: day(3), note: "Travelling to Canada", code: "654321" });
    });

  test.each([
    ["your own entry (403)", { status: 403, body: { detail: OWN } }, OWN],
    ["the date (422)", { status: 422, body: { detail: BAD_DATE } }, BAD_DATE],
    ["a lock on your codes (429)", { status: 429, body: { detail: LOCKED_SAID, code: "locked", until: LOCK_UNTIL } },
     `${LOCKED_SAID} Try again after ${checkedAgain(LOCK_UNTIL, NOW)}.`],
  ])("every refusal is said in the dialog: %s", async (_, refusal, said) => {
    const { user } = list({ [ALLOW("e1")]: refusal });
    const dialog = await openAllow(user);
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent(said));
    expect(within(dialog).getByRole("alert")).toHaveFocus();
  });

  test("an entry not there any more: the dialog goes, the list is read again and says so", async () => {
    const { server, user } = list({ [LIST]: [answer(BLOCKED, COPIED), answer(COPIED)],
                                    [ALLOW("e1")]: { status: 404, body: { detail: GONE } } });
    const dialog = await openAllow(user);
    await user.click(within(dialog).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(alertRegion()).toHaveTextContent(GONE));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(LIST)).toHaveLength(2);
  });

  test("Cancel sends nothing", async () => {
    const { server, user } = list();
    const dialog = await openAllow(user);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(ALLOW("e1"))).toHaveLength(0);
  });
});

describe("the code to go on meanwhile (N19, N125)", () => {
  const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                        code: "confirm_again" } };
  const ME = { role: "org_admin", tenant_id: "t1", email: "admin@example.test", department_scope: null };

  test("all countries' code is not sent again after it - each code works once", async () => {
    setSession(ME);
    const server = fakeServer({ [ALLOW("e1")]: [PAUSED, ALLOWED], "POST /api/v1/auth/session/confirm": { body: {} } });
    const asked = allowUntil("e1", { scope: "any", until: day(7), code: "123456" });
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    expect((await asked.catch((e) => e)).code).toBe("not_resent");
    expect(server.sent(ALLOW("e1"))).toHaveLength(1);
  });

  test("these countries go again after it - no code in them", async () => {
    setSession(ME);
    const server = fakeServer({ [ALLOW("e1")]: [PAUSED, ALLOWED], "POST /api/v1/auth/session/confirm": { body: {} } });
    const asked = allowUntil("e1", { scope: "these", until: day(7) });
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    expect(await asked).toEqual(ALLOWED.body);
    expect(server.sent(ALLOW("e1"))).toHaveLength(2);
  });
});

describe("the country picker", () => {
  const THIRTY = Object.keys(NAMES).slice(0, 30);

  test("finds a country by its code too, lists each once, and takes at most 30", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<CountryPicker legend="Countries" chosen={THIRTY} onChange={onChange} />);
    const search = screen.getByLabelText("Find a country by name or code");
    await user.type(search, "gb");
    expect(screen.getByRole("checkbox", { name: "United Kingdom (GB)" })).toBeDisabled();     // 30 already
    await user.clear(search);
    await user.type(search, "an");
    expect(screen.getAllByRole("checkbox", { name: "Andorra (AD)" })).toHaveLength(1);         // listed: not again
    expect(screen.getByRole("checkbox", { name: "Andorra (AD)" })).toBeEnabled();
    expect(screen.getByText("30 chosen - at most 30.")).toBeInTheDocument();
  });
});

describe("an active allowance", () => {
  test("shows on its entry, with Remove - asked first; yes removes it and the list is read again", async () => {
    const { server, user } = list({ [LIST]: [answer(ALLOWED_ONE), answer(BLOCKED)],
                                    [REMOVE("a1")]: { body: { status: "removed" } } });
    const row = await rowOf("ana@example.test");
    expect(row).toHaveTextContent(
      `Allowed from United States (US) and Canada (CA) until the end of 25 November 2026 - by boss@example.test.`);
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    const dialog = screen.getByRole("dialog", { name: "Remove this allowance?" });
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(server.sent(REMOVE("a1"))).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Yes, remove it" }));
    await waitFor(() => expect(statusRegion()).toHaveTextContent(REMOVED_SAID));
    expect(server.sent(REMOVE("a1"))).toHaveLength(1);
    expect(server.sent(REMOVE("a1"))[0].headers["X-CSRF-Token"]).toBe("csrf-1");
    expect(server.sent(LIST)).toHaveLength(2);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("from any country, said so; one not active any more: said, the list read again", async () => {
    const { server, user } = list({ [LIST]: [answer(entry("e1", { allowances: [ANY] })), answer(BLOCKED)],
                                    [REMOVE("a2")]: { status: 404, body: { detail: NO_ALLOWANCE } } });
    const row = await rowOf("ana@example.test");
    expect(row).toHaveTextContent(`Allowed from any country until the end of 25 November 2026 - by boss@example.test.`);
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, remove it" }));
    await waitFor(() => expect(alertRegion()).toHaveTextContent(NO_ALLOWANCE));
    expect(server.sent(LIST)).toHaveLength(2);
  });

  test("the entries an allowance is active on have a list of their own", async () => {
    const { server, user } = list({ [LIST]: [answer(BLOCKED, COPIED), answer(ALLOWED_ONE)] });
    await rowOf("ana@example.test");
    await user.click(screen.getByRole("button", { name: "Allowed" }));
    expect(await screen.findByRole("heading", { level: 3, name: "Allowed" })).toBeInTheDocument();
    expect(server.sent(LIST)[1].query.get("state")).toBe("allowed");
    expect(await rowOf("ana@example.test")).toHaveTextContent("Allowed from United States (US) and Canada (CA)");
  });
});
