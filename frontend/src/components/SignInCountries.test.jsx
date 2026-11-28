// Manage -> Settings: the sign-in countries (Phase 7b, N185-N187, N194, N208,
// N209; step 8 item 2). An administrator reads the setting with what is around
// it - the country data's date (a red line when there is none), their address
// now (and the lookup service's remembered answer with the tick), the lookup's
// state under its credit line - and saves Off, Alert or Block with the
// countries (1 to 30), the time zone and the tick, with their own code. Every
// refusal is said, the focus on it. Operators and viewers have no section. The
// page is driven through Manage -> Settings; only fetch is replaced.
import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import process from "node:process";
import { describe, expect, test, vi } from "vitest";
import ManageSettings from "./ManageSettings.jsx";
import { confirmNetwork, pendingQuestion } from "../api.js";
import { localDateTime } from "../time.js";
import { checkedAgain } from "../twoStep.js";
import { fakeServer, signIn } from "../test/server.js";

const PAGE = "GET /api/v1/tenants/t1/manage/sign-in-countries";
const SAVE = "PUT /api/v1/tenants/t1/manage/sign-in-countries";
const SCORING = { "GET /api/v1/tenants/t1/manage/settings": { body: {
  aggregation: "blend", blend_alpha: 0.5, aggregation_source: "default", alpha_source: "default",
  default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] } } };
const FR = { code: "FR", name: "France (FR)" };
const DE = { code: "DE", name: "Germany (DE)" };
const LOOKUP = { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                 credit_url: "https://ipinfo.io", service: false, last_answer: null, not_asked_yesterday: 0 };
const SERVICE = { ...LOOKUP, service: true };
const setting = (extra = {}) => ({
  tenant_id: "t1", mode: "off", countries: [], time_zone: null, second_source: false, updated_at: null,
  updated_by: null, your_address: { country: "FR", name: "France (FR)", second: null, second_name: null },
  data: { has_data: true, date: "2026-11-10", is_old: false }, install_off: false, lookup_service: false,
  install_switch_unknown: false, warning: null, lookup: LOOKUP, portal_token: true, portal_read_at: null,
  changed: false, ...extra });
const BLOCK = setting({ mode: "block", countries: [FR, DE], time_zone: "Europe/Paris", second_source: true,
                        lookup_service: true, lookup: SERVICE, updated_at: "2026-11-18T08:00:00Z",
                        updated_by: "boss@example.test" });
const SAVED = "Saved. The other administrators are told by email. The portal follows the change within 5 minutes.";
const UNCHANGED = "Nothing was changed - the setting was already this.";
// the server's warning as it is since FX133 (W49-1): it no longer says "The setting was saved." after the page's
// own "Saved." (backend api/manage/sign_in_countries.py NO_ANSWER)
const NO_ANSWER = "The lookup service did not answer in time, so your own address was checked with the registry "
  + "files only.";
const NO_SERVICE = "This server has no lookup service set up, so this cannot be ticked - its operator sets "
  + "COUNTRY_LOOKUP and its key.";
const TICK_HINT = "Only each network's first address is sent, at most once a day. When it does not answer in "
  + "time, the registry files decide.";
const TICK = "Also check with IPinfo Lite - the network part of each new address is sent to it.";
const CODE = "Your code from your authenticator app";
const ZONE = "Your organisation's time zone";
const day = (ymd) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
  .format(new Date(`${ymd}T00:00:00Z`));

function page(routes = {}, role = "org_admin") {
  signIn({ role });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...SCORING, [PAGE]: { body: setting() }, ...routes });
  render(<ManageSettings tenantId="t1" role={role} />);
  return { server, user: userEvent.setup() };
}
async function section() {
  const heading = await screen.findByRole("heading", { name: "Sign-in countries" });
  const panel = heading.closest(".panel");
  await within(panel).findByRole("button", { name: "Save sign-in countries" });
  return panel;
}
const paragraph = (sec, text) => within(sec).getByText((_, el) => el?.tagName === "P" && el.textContent === text);
async function typeCode(user, sec, code = "123456") {
  await user.type(within(sec).getByLabelText(CODE), code);
}
const save = (user, sec) => user.click(within(sec).getByRole("button", { name: "Save sign-in countries" }));

describe("what the page says", () => {
  test("an administrator reads Off, the data's date and their address now - and nothing else is asked",
    async () => {
      const { server } = page();
      const sec = await section();
      expect(within(sec).getByRole("radio", { name: /^Off/ })).toBeChecked();
      expect(paragraph(sec, `Country data: the internet registries' files of ${day("2026-11-10")}.`)).toBeTruthy();
      expect(paragraph(sec, "Your address now: France (FR).")).toBeTruthy();
      // Off: no countries, no time zone, no tick; no lookup answer or state: no credit line
      expect(within(sec).queryByText("The trusted countries (1 to 30)")).toBeNull();
      expect(within(sec).queryByLabelText(ZONE)).toBeNull();
      expect(within(sec).queryByRole("checkbox")).toBeNull();
      expect(within(sec).queryByText(/powered by/)).toBeNull();
      expect(within(sec).queryByText(/Last changed/)).toBeNull();
      expect(server.sent(PAGE)).toHaveLength(1);
    });

  test.each(["operator", "dept_viewer"])("a %s has no section, and it is not asked for", async (role) => {
    const { server } = page({}, role);
    await screen.findByText("Scoring model");
    expect(screen.queryByRole("heading", { name: "Sign-in countries" })).toBeNull();
    expect(server.sent(PAGE)).toHaveLength(0);
  });

  test("a saved Block setting: its countries, time zone and tick; both answers; the lookup's state; who changed it",
    async () => {
      const last = "2026-11-18T09:30:00Z";
      page({ [PAGE]: { body: { ...BLOCK, lookup: { ...SERVICE, last_answer: last, not_asked_yesterday: 3 },
                               your_address: { country: "FR", name: "France (FR)", second: "DE",
                                               second_name: "Germany (DE)" } } } });
      const sec = await section();
      expect(within(sec).getByRole("radio", { name: /^Block/ })).toBeChecked();
      expect(within(sec).getByRole("checkbox", { name: "France (FR)" })).toBeChecked();
      expect(within(sec).getByRole("checkbox", { name: "Germany (DE)" })).toBeChecked();
      expect(within(sec).getByLabelText(ZONE)).toHaveValue("Europe/Paris");
      const tick = within(sec).getByRole("checkbox", { name: TICK });
      expect(tick).toBeChecked();
      expect(tick).toBeEnabled();
      expect(tick).toHaveAccessibleDescription(TICK_HINT);
      expect(paragraph(sec, "Your address now: France (FR). The lookup service places it in Germany (DE).")).toBeTruthy();
      expect(paragraph(sec, `The lookup service (IPinfo Lite): Its last answer came ${localDateTime(last)}. Yesterday `
        + "(UTC) it could not be asked 3 times - those sign-ins and signed-in sessions were checked with the registry "
        + "files only.")).toBeTruthy();
      const credit = paragraph(sec, "IP address data is powered by IPinfo");
      expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io");
      expect(paragraph(sec, `Last changed by boss@example.test, ${localDateTime("2026-11-18T08:00:00Z")}.`))
        .toBeTruthy();
    });

  test("the credit line is the server's own words and link", async () => {
    page({ [PAGE]: { body: { ...BLOCK, lookup: { ...SERVICE, credit: "Country data is powered by IPinfo",
                                                 credit_url: "https://ipinfo.io/credit" } } } });
    const credit = paragraph(await section(), "Country data is powered by IPinfo");
    expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io/credit");
  });

  test("no country data is said in red; old data is still used, and said", async () => {
    page({ [PAGE]: { body: setting({ data: { has_data: false, date: null, is_old: false },
                                     your_address: { country: null, name: null, second: null, second_name: null } }) } });
    const sec = await section();
    const red = paragraph(sec, "This server has no country data yet, so Alert and Block cannot be saved: they would "
      + "check nothing.");
    expect(red).toHaveClass("banner-error");
    expect(paragraph(sec, "Your address now: not known.")).toBeTruthy();
    expect(within(sec).queryByText(/Country data: the internet/)).toBeNull();
  });

  test("data more than 7 days old", async () => {
    page({ [PAGE]: { body: setting({ data: { has_data: true, date: "2026-11-01", is_old: true } }) } });
    expect(paragraph(await section(), `Country data: the internet registries' files of ${day("2026-11-01")}. They are `
      + "more than 7 days old - still used, but this server may not be getting new ones: its log says why."))
      .toBeTruthy();
  });

  test("the install's switch, and a private network, are said", async () => {
    page({ [PAGE]: { body: setting({ install_off: true, your_address: { country: "private", name: "a private network",
                                                                         second: null, second_name: null } }) } });
    const sec = await section();
    expect(paragraph(sec, "This server has the check switched off for every organisation (SIGN_IN_COUNTRIES=off): what "
      + "you save here applies once its operator switches it on again.")).toBeTruthy();
    expect(paragraph(sec, "Your address now: a private network.")).toBeTruthy();
    expect(paragraph(sec, "If you are not on the server's own network, this server may not see real addresses - its "
      + "operator checks FORWARDED_ALLOW_IPS.")).toBeTruthy();
  });

  test("a value this server's switch does not know is said - it is taken as on (F6, N436)", async () => {
    page({ [PAGE]: { body: setting({ install_switch_unknown: true }) } });
    const sec = await section();
    expect(paragraph(sec, "This server's switch (SIGN_IN_COUNTRIES) has a value it does not know, so it is taken as "
      + "on: what you save here applies. Its operator sets it to on or off.").className).toContain("banner-error");
    expect(within(sec).queryByText(/switched off for every organisation/)).toBeNull();
  });

  test("an unknown country is no private network", async () => {
    page({ [PAGE]: { body: setting({ your_address: { country: "unknown", name: "an unknown country", second: null,
                                                     second_name: null } }) } });
    const sec = await section();
    expect(paragraph(sec, "Your address now: an unknown country.")).toBeTruthy();
    expect(within(sec).queryByText(/FORWARDED_ALLOW_IPS/)).toBeNull();
  });

  const ADDRESS = (second, secondName) => ({ country: "FR", name: "France (FR)", second, second_name: secondName });

  test("the lookup's answer for your address: none yet - and its state with no answer yet", async () => {
    page({ [PAGE]: { body: { ...BLOCK, your_address: ADDRESS(null, null) } } });
    const sec = await section();
    expect(paragraph(sec, "Your address now: France (FR). The lookup service has no answer for it yet.")).toBeTruthy();
    expect(paragraph(sec, "The lookup service (IPinfo Lite): It has not answered yet. Yesterday (UTC) it could be "
      + "asked every time.")).toBeTruthy();
  });

  test("the lookup's no country, and one question it could not be asked", async () => {
    page({ [PAGE]: { body: { ...BLOCK, lookup: { ...SERVICE, not_asked_yesterday: 1 },
                             your_address: ADDRESS("none", "no country") } } });
    const sec = await section();
    expect(paragraph(sec, "Your address now: France (FR). The lookup service names no country for it.")).toBeTruthy();
    expect(within(sec).getByText(/could not be asked 1 time - those/)).toBeInTheDocument();
  });

  test("without the tick saved, no second answer is said", async () => {
    page({ [PAGE]: { body: { ...BLOCK, second_source: false } } });
    expect(paragraph(await section(), "Your address now: France (FR).")).toBeTruthy();
  });

  test("the credit line goes with a lookup answer shown, even without a service now", async () => {
    page({ [PAGE]: { body: { ...BLOCK, lookup: LOOKUP, lookup_service: false, your_address: ADDRESS("DE", "Germany (DE)") } } });
    const sec = await section();
    expect(within(sec).getByText(/powered by/)).toBeInTheDocument();
    expect(within(sec).queryByText(/The lookup service \(IPinfo Lite\)/)).toBeNull();     // no service: no state
  });

  test("no credit line for the lookup's no country, without a service", async () => {
    page({ [PAGE]: { body: { ...BLOCK, lookup: LOOKUP, lookup_service: false, your_address: ADDRESS("none", "no country") } } });
    expect(within(await section()).queryByText(/powered by/)).toBeNull();
  });

  test("the tick cannot be ticked without a service - one line says why", async () => {
    page({ [PAGE]: { body: setting({ mode: "alert", countries: [FR], time_zone: "Europe/Paris" }) } });
    const tick = within(await section()).getByRole("checkbox", { name: TICK });
    expect(tick).toBeDisabled();
    expect(tick).toHaveAccessibleDescription(NO_SERVICE);
  });

  test("a box ticked before a service went away can be unticked", async () => {
    const { user } = page({ [PAGE]: { body: { ...BLOCK, lookup: LOOKUP, lookup_service: false } } });
    const tick = within(await section()).getByRole("checkbox", { name: TICK });
    expect(tick).toBeEnabled();
    await user.click(tick);
    expect(tick).not.toBeChecked();
    expect(tick).toBeDisabled();                       // unticked, it cannot be ticked again
  });

  test("a load that fails is said", async () => {
    page({ [PAGE]: { status: 500, body: { detail: "The database is busy." } } });
    expect(await screen.findByText("Couldn't load the sign-in countries: The database is busy.")).toBeInTheDocument();
  });

  test("the section does not wait for the scoring model - nor fall with it", async () => {
    page({ "GET /api/v1/tenants/t1/manage/settings": () => new Promise(() => {}) });      // never answered
    await section();
    expect(screen.getByText("Loading...")).toBeInTheDocument();
    cleanup();
    page({ "GET /api/v1/tenants/t1/manage/settings": { status: 500, body: { detail: "No settings here." } } });
    expect(await screen.findByText("Couldn't load settings: No settings here.")).toBeInTheDocument();
    await section();                                     // still there once the scoring model has failed
    expect(screen.getByText("Couldn't load settings: No settings here.")).toBeInTheDocument();
  });

  test("the file's date is its own day wherever the viewer is", async () => {
    const zone = process.env.TZ;
    process.env.TZ = "America/Los_Angeles";              // midnight UTC is the evening before there
    try {
      page();
      expect(paragraph(await section(), `Country data: the internet registries' files of ${day("2026-11-10")}.`))
        .toBeTruthy();
      expect(day("2026-11-10")).toBe(new Intl.DateTimeFormat(undefined, { dateStyle: "medium" })
        .format(new Date(2026, 10, 10)));
    } finally {
      process.env.TZ = zone;
      if (zone === undefined) delete process.env.TZ;
    }
  });
});

describe("a save", () => {
  test("Alert with a country found by name, a time zone and the code: sent whole, then said - the code emptied",
    async () => {
      const answer = setting({ mode: "alert", countries: [FR], time_zone: "Europe/Paris",
                               updated_at: "2026-11-19T10:00:00Z", updated_by: "admin@example.test", changed: true });
      const { server, user } = page({ [SAVE]: { body: answer } });
      const sec = await section();
      await user.click(within(sec).getByRole("radio", { name: /^Alert/ }));
      await user.type(within(sec).getByLabelText("Find a country by name or code"), "fran");
      await user.click(within(sec).getByRole("checkbox", { name: "France (FR)" }));
      const zone = within(sec).getByLabelText(ZONE);
      await user.clear(zone);
      await user.type(zone, " Europe/Paris ");
      await typeCode(user, sec);
      await save(user, sec);
      await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(SAVED));
      expect(server.sent(SAVE).map((r) => r.json())).toEqual([
        { mode: "alert", countries: ["FR"], time_zone: "Europe/Paris", second_source: false, code: "123456" }]);
      expect(within(sec).getByLabelText(CODE)).toHaveValue("");
      expect(paragraph(sec, `Last changed by admin@example.test, ${localDateTime("2026-11-19T10:00:00Z")}.`))
        .toBeTruthy();
    });

  test("a save that changed nothing says so", async () => {
    const { user } = page({ [PAGE]: { body: BLOCK }, [SAVE]: { body: { ...BLOCK, changed: false } } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(UNCHANGED));
  });

  test("the save's warning is said after it saves", async () => {
    const answer = { ...BLOCK, updated_at: "2026-11-19T10:00:00Z", warning: NO_ANSWER, changed: true };
    const { server, user } = page({ [PAGE]: { body: BLOCK }, [SAVE]: { body: answer } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(`${SAVED} ${NO_ANSWER}`));
    expect(server.sent(SAVE)[0].json()).toEqual({ mode: "block", countries: ["FR", "DE"], time_zone: "Europe/Paris",
                                                  second_source: true, code: "123456" });
  });

  test("Off sends no countries, no time zone and no tick", async () => {
    const { server, user } = page({ [PAGE]: { body: BLOCK },
                                    [SAVE]: { body: setting({ updated_at: "2026-11-19T10:00:00Z", changed: true }) } });
    const sec = await section();
    await user.click(within(sec).getByRole("radio", { name: /^Off/ }));
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(SAVED));
    expect(server.sent(SAVE)[0].json()).toEqual({ mode: "off", countries: [], time_zone: null, second_source: false,
                                                  code: "123456" });
  });

  test("a country unticked, and the tick ticked, are sent so - then the page is the saved setting", async () => {
    const answer = { ...BLOCK, countries: [FR], updated_at: "2026-11-19T10:00:00Z", changed: true };
    const { server, user } = page({ [PAGE]: { body: { ...BLOCK, second_source: false } }, [SAVE]: { body: answer } });
    const sec = await section();
    await user.click(within(sec).getByRole("checkbox", { name: "Germany (DE)" }));
    await user.click(within(sec).getByRole("checkbox", { name: TICK }));
    await typeCode(user, sec, " 123456 ");
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(SAVED));
    expect(server.sent(SAVE)[0].json()).toEqual({ mode: "block", countries: ["FR"], time_zone: "Europe/Paris",
                                                  second_source: true, code: "123456" });
    expect(within(sec).queryByRole("checkbox", { name: "Germany (DE)" })).toBeNull();     // the saved ones only
    expect(within(sec).getByRole("checkbox", { name: "France (FR)" })).toBeChecked();
  });

  test.each([
    ["no_country_data", "This server has no country data yet, so Alert and Block cannot check anything. Nothing was saved."],
    ["no_lookup_service", "This server has no lookup service set up, so it cannot also check with one. Nothing was saved."],
    ["no_address", "This server cannot see the address your request came from, so Alert and Block would check nobody. "
      + "It may be behind a proxy it does not trust: check FORWARDED_ALLOW_IPS. Nothing was saved."],
    ["own_network_outside", "Your own address now is outside the countries you chose: this setting would stop you "
      + "too. Add your country, or save it from inside one of them. Nothing was saved."],
  ])("409 %s is said in the server's words, the focus on it - the code kept (it was not used)", async (code, detail) => {
    const { user } = page({ [PAGE]: { body: BLOCK }, [SAVE]: { status: 409, body: { detail, code } } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert).toHaveTextContent(detail));
    expect(alert).toHaveFocus();
    expect(within(sec).getByLabelText(CODE)).toHaveValue("123456");
    expect(within(sec).getByRole("status")).toBeEmptyDOMElement();
  });

  test("a wrong code is said and the field emptied for the next one; a lock says from when", async () => {
    const wrong = "That code is not right. Type the code your authenticator app shows now.";
    const locked = "Too many wrong codes for this account - codes are not checked again for a while.";
    const until = "2026-11-19T11:15:00Z";
    const { user } = page({ [PAGE]: { body: BLOCK }, [SAVE]: [
      { status: 403, body: { detail: wrong, code: "wrong_code" } },
      { status: 429, body: { detail: locked, code: "locked", until } }] });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert).toHaveTextContent(wrong));
    expect(within(sec).getByLabelText(CODE)).toHaveFocus();       // the field's, for the next code (FX43)
    expect(within(sec).getByLabelText(CODE)).toHaveValue("");
    await typeCode(user, sec, "654321");
    await save(user, sec);
    await waitFor(() => expect(alert).toHaveTextContent(`${locked} Try again after ${checkedAgain(until)}.`));
  });

  test.each([
    ["no country", (body) => ({ ...body, countries: [] }), "Choose at least one country."],
    ["no time zone", (body) => ({ ...body, time_zone: null }), null],
  ])("Alert or Block with %s is said before anything is sent", async (_, change, said) => {
    const { server, user } = page({ [PAGE]: { body: change(BLOCK) } });
    const sec = await section();
    if (said === null) await user.clear(within(sec).getByLabelText(ZONE));      // none saved: the browser's own
    await typeCode(user, sec);
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    expect(alert).toHaveTextContent(said || "Type your organisation's time zone - an IANA name, such as Europe/Paris.");
    expect(alert).toHaveFocus();
    expect(server.sent(SAVE)).toHaveLength(0);
  });

  test("no code is said before anything is sent", async () => {
    const { server, user } = page({ [PAGE]: { body: BLOCK } });
    const sec = await section();
    await typeCode(user, sec, "   ");
    await save(user, sec);
    expect(within(sec).getByRole("alert")).toHaveTextContent("Type the code your authenticator app shows now.");
    expect(within(sec).getByRole("alert")).toHaveFocus();
    expect(server.sent(SAVE)).toHaveLength(0);
  });

  test("a new time zone starts as the viewer's own, and the field offers the IANA names", async () => {
    page({ [PAGE]: { body: setting({ mode: "alert", countries: [FR] }) } });
    const sec = await section();
    const zone = within(sec).getByLabelText(ZONE);
    expect(zone).toHaveValue(Intl.DateTimeFormat().resolvedOptions().timeZone);
    const names = [...document.getElementById(zone.getAttribute("list")).querySelectorAll("option")].map((o) => o.value);
    expect(names).toContain("Europe/Paris");
  });

  test("the code is not sent again after the code to go on - each code works once", async () => {
    const paused = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                          code: "confirm_again" } };
    const { server, user } = page({ [PAGE]: { body: BLOCK }, [SAVE]: [paused, { body: BLOCK }],
                                    "POST /api/v1/auth/session/confirm": { body: {} } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert).toHaveTextContent(
      "This network needed your code first, so nothing was changed - type the next code your app shows."));
    expect(within(sec).getByLabelText(CODE)).toHaveValue("");
    expect(server.sent(SAVE)).toHaveLength(1);
  });
});
