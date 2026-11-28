// The setting page says the lookup service's refusal with its country (Phase
// 7b, review FX33 - the browser check's BD3; N502). With the lookup ticked, a
// save is refused when the LOOKUP SERVICE places the saver's own network
// outside the countries chosen - though the registry files put it inside, and
// the page says "Your address now: Jordan (JO)." with Jordan chosen. The
// server's 409 has a code of its own (`own_network_outside_lookup`) and the
// service's answer (`second`, `second_name`): the page says it in its own
// words, with that country - and IPinfo's credit line, as wherever one of its
// answers shows. The registry files' refusal keeps its sentence (pinned in
// SignInCountries.test.jsx). Only fetch is replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { ALERT_JO, CODE, CREDIT, LOOKUP, PAGE, SAVE, TICK, page, paragraph, save, section, setting, typeCode }
  from "../test/signInCountries.jsx";

const said = (country) => `The lookup service places your own address now in ${country} - outside the countries `
  + `you chose, so this setting would stop you too. Add ${country}, or save it from inside one of them. `
  + "Nothing was saved.";
// the server's own sentence (N502: it names the lookup service and the country - agent A's words, c900049; the
// page says its own words when the answer carries the country)
const SERVERS = "The lookup service (IPinfo Lite) places your own address now in France (FR), outside the countries "
  + "you chose: this setting would stop you too. Add France (FR), or save it from inside one of them. Nothing was "
  + "saved.";
const refused = (extra = {}) => ({ status: 409, body: { detail: SERVERS, code: "own_network_outside_lookup",
                                                        second: "FR", second_name: "France (FR)", ...extra } });
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
// the tick saved earlier; no service when the page was read (none set up then) and no remembered answer: the
// page shows no answer of the service - and no credit line
const NO_ANSWER_SHOWN = setting({ mode: "alert", countries: ALERT_JO.countries, time_zone: "Asia/Amman",
                                  second_source: true, lookup: LOOKUP, updated_at: ALERT_JO.updated_at,
                                  updated_by: ALERT_JO.updated_by });

describe("a save the lookup service refuses (FX33, N502)", () => {
  test.each([["FR", "France (FR)"], ["DE", "Germany (DE)"]])(
    "is said in the page's words with the service's country (%s) - the focus on it, the code kept (not used)",
    async (code, name) => {
      const { server, user } = page({ [PAGE]: { body: ALERT_JO },
                                      [SAVE]: refused({ second: code, second_name: name }) });
      const sec = await section();
      expect(paragraph(sec, "Your address now: Jordan (JO).")).not.toBeNull();       // the files: inside
      await user.click(within(sec).getByRole("checkbox", { name: TICK }));
      await typeCode(user, sec);
      await save(user, sec);
      const alert = within(sec).getByRole("alert");
      await waitFor(() => expect(alert.textContent).toBe(said(name)));
      expect(alert).toHaveFocus();
      expect(within(sec).getByLabelText(CODE)).toHaveValue("123456");
      expect(within(sec).getByRole("status")).toBeEmptyDOMElement();
      expect(server.sent(SAVE).map((r) => r.json())).toEqual([
        { mode: "alert", countries: ["JO"], time_zone: "Asia/Amman", second_source: true, code: "123456" }]);
    });

  test("without the service's country in the answer, the server's own sentence is said", async () => {
    const { user } = page({ [PAGE]: { body: { ...ALERT_JO, second_source: true } },
                            [SAVE]: refused({ second: null, second_name: null }) });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(SERVERS));
  });

  test("IPinfo's credit line goes with it - also on a page that showed no answer of the service before - and "
    + "not with the next refusal", async () => {
    const { user } = page({ [PAGE]: { body: NO_ANSWER_SHOWN }, [SAVE]: [refused(),
      { status: 403, body: { detail: WRONG, code: "wrong_code" } }] });
    const sec = await section();
    expect(within(sec).queryByText(/powered by/)).toBeNull();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(said("France (FR)")));
    const credit = paragraph(sec, CREDIT);
    expect(credit).not.toBeNull();
    expect(within(credit).getByRole("link", { name: "IPinfo" })).toHaveAttribute("href", "https://ipinfo.io");
    await save(user, sec);                              // the next refusal shows no answer of the service
    await waitFor(() => expect(within(sec).getByRole("alert")).toHaveTextContent(WRONG));
    expect(within(sec).queryByText(/powered by/)).toBeNull();
  });

  test("... nor once the next save goes through", async () => {
    const saved = { ...NO_ANSWER_SHOWN, countries: [...ALERT_JO.countries, { code: "FR", name: "France (FR)" }],
                    updated_at: "2026-11-23T10:00:00Z", updated_by: "admin@example.test" };
    const { user } = page({ [PAGE]: { body: NO_ANSWER_SHOWN }, [SAVE]: [refused(), { body: saved }] });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(paragraph(sec, CREDIT)).not.toBeNull());
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).not.toBeEmptyDOMElement());
    expect(within(sec).getByRole("alert")).toBeEmptyDOMElement();
    expect(within(sec).queryByText(/powered by/)).toBeNull();
  });
});
