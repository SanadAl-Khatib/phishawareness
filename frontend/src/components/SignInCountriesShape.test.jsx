// The setting's answer is checked before the page draws it (Phase 7b, review
// FX47 - the React review's R3, the console half; N464, FX29's rule). The
// console took any JSON as the setting: an answer without `lookup` threw in
// the render and - with no error boundary - React took the whole page down,
// the Scoring model too; an answer of another shape read as a setting. Now
// every field the page draws is checked: an answer of another shape is a
// failed read, said on the section's load line; an unreadable answer to a
// save is said in the form, and the page stays as it was. Only fetch is
// replaced.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { getSignInCountries, saveSignInCountries } from "../api.js";
import { fakeServer, signIn } from "../test/server.js";
import { ALERT_JO, PAGE, SAVE, page, paragraph, save, section, typeCode } from "../test/signInCountries.jsx";

const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
const UNREAD = "The server's answer to the save could not be read, so this page cannot tell whether the setting was "
  + "saved. Load the page again to see it.";
const good = ALERT_JO;
const without = (key) => Object.fromEntries(Object.entries(good).filter(([k]) => k !== key));
const address = (extra) => ({ ...good, your_address: { ...good.your_address, ...extra } });
const data = (extra) => ({ ...good, data: { ...good.data, ...extra } });
const lookup = (extra) => ({ ...good, lookup: { ...good.lookup, ...extra } });

// every field the page draws, broken one at a time
const BAD = [
  ["no object at all", null],
  ["an empty object", {}],
  ["a list", [good]],
  ["no mode", without("mode")],
  ["a mode the page does not know", { ...good, mode: "maybe" }],
  ["countries that are not a list", { ...good, countries: "JO" }],
  ["a country with no name", { ...good, countries: [{ code: "JO" }] }],
  ["a country with no code", { ...good, countries: [{ name: "Jordan (JO)" }] }],
  ["no time zone field", without("time_zone")],
  ["a time zone that is not text", { ...good, time_zone: 3 }],
  ["a tick that is not yes or no", { ...good, second_source: "yes" }],
  ["a change time that is no time", { ...good, updated_at: "yesterday" }],
  ["a saver that is not text", { ...good, updated_by: 7 }],
  ["no address", without("your_address")],
  ["an address that is not an object", { ...good, your_address: "JO" }],
  ["an address's country that is not text", address({ country: 1 })],
  ["an address's name that is not text", address({ name: 1 })],
  ["the lookup's answer that is not text", address({ second: 1 })],
  ["the lookup's country name that is not text", address({ second_name: 1 })],
  ["no data", without("data")],
  ["data without a yes or no", data({ has_data: "yes" })],
  ["data with a date that is no day", data({ date: "soon" })],
  ["data with a day that does not exist", data({ date: "2026-13-45" })],
  ["data with a month for its day", data({ date: "2026-11" })],
  ["data with a day past its month's end", data({ date: "2026-02-30" })],
  ["data without its date", data({ date: null })],
  ["data whose age is not yes or no", data({ is_old: null })],
  ["the switch that is not yes or no", { ...good, install_off: "no" }],
  ["the unknown switch that is not yes or no", { ...good, install_switch_unknown: null }],
  ["a warning that is not text", { ...good, warning: 1 }],
  ["no lookup", without("lookup")],
  ["no provider", lookup({ provider: "" })],
  ["no credit words", lookup({ credit: null })],
  ["a credit link that is not text", lookup({ credit_url: 1 })],
  ["a service that is not yes or no", lookup({ service: "true" })],
  ["a last answer that is no time", lookup({ last_answer: "never" })],
  ["yesterday's misses that are not a count", lookup({ not_asked_yesterday: "3" })],
  ["yesterday's misses below nought", lookup({ not_asked_yesterday: -1 })],
];

describe("the setting's answer (FX47, R3)", () => {
  test.each(BAD)("%s is a failed read", async (_, body) => {
    signIn({ role: "org_admin" });
    fakeServer({ [PAGE]: { body } });
    await expect(getSignInCountries("t1")).rejects.toThrow(NOT_PROPER);
  });

  test("a good answer is read - with no data, no time zone, no saver and no last answer as nulls", async () => {
    const plain = { ...good, time_zone: null, updated_at: null, updated_by: null,
                    data: { has_data: false, date: null, is_old: false },
                    lookup: { ...good.lookup, last_answer: null },
                    your_address: { country: null, name: null, second: null, second_name: null } };
    signIn({ role: "org_admin" });
    fakeServer({ [PAGE]: { body: plain } });
    await expect(getSignInCountries("t1")).resolves.toEqual(plain);
  });

  test("an answer without `lookup` is said on the section's load line - the page stays", async () => {
    page({ [PAGE]: { body: without("lookup") } });
    expect(await screen.findByText(`Couldn't load the sign-in countries: ${NOT_PROPER}`)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Scoring model" })).toBeInTheDocument();
  });

  test("an unreadable answer to a save is said in the form - the page stays as it was", async () => {
    const { server, user } = page({ [PAGE]: { body: good }, [SAVE]: { body: without("lookup") } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(UNREAD));
    expect(server.sent(SAVE)).toHaveLength(1);
    expect(within(sec).getByRole("radio", { name: /^Alert/ })).toBeChecked();          // the setting as last read
    expect(paragraph(sec, "Your address now: Jordan (JO).")).not.toBeNull();
    expect(within(sec).getByRole("status")).toBeEmptyDOMElement();
    expect(screen.getByRole("heading", { name: "Scoring model" })).toBeInTheDocument();
  });

  test("the save's own answer is checked as the read is", async () => {
    signIn({ role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    fakeServer({ [SAVE]: { body: { ...good, mode: "maybe" } } });
    await expect(saveSignInCountries("t1", { mode: "alert", countries: ["JO"], time_zone: "Asia/Amman",
                                             second_source: false, code: "123456" })).rejects.toThrow(UNREAD);
  });
});
