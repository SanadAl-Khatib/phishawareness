// With this server's switch off (SIGN_IN_COUNTRIES=off) the setting page says nothing of the lookup service for
// "Your address now" (Phase 7b, review FX91 - the re-review's RF2-2; N627, the portal card's rule - FX75, N613).
// No sign-in and no running session asks the service then (the check is Off for every organisation), so "The
// lookup service has no answer for it yet." promised an answer the checks will not ask for; a remembered answer
// ("places it in ...", "names no country for it") is not said either, nor that a private network is never asked -
// and IPinfo's credit, which goes with an answer shown, goes with it. The switched-off banner says why. With the
// switch on, every line is as before; the lookup service's own line - that it is set up (review FX109: no
// yesterday's count while the switch is off - SignInCountriesSwitchOffState.test.jsx) - and its credit stay, as the
// portal card names its service. Driven through Manage -> Settings with the page's own fixtures; only fetch is
// replaced.
import { within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { ALERT_JO, CREDIT, FR, LOOKUP, PAGE, page, paragraph, section } from "../test/signInCountries.jsx";

const INSTALL_OFF = "This server has the check switched off for every organisation (SIGN_IN_COUNTRIES=off): what "
  + "you save here applies once its operator switches it on again.";
const address = (country, name, second = null, second_name = null) => ({ country, name, second, second_name });
const ticked = (extra) => ({ ...ALERT_JO, second_source: true, ...extra });

async function shown(body) {
  page({ [PAGE]: { body } });
  const sec = await section();
  const line = [...sec.querySelectorAll("p")].find((p) => p.textContent.startsWith("Your address now")).textContent;
  return { sec, line };
}

// [the case, the setting saved with the tick, the address line with the switch on]
const CASES = [
  ["Alert, an address inside", ticked({}),
   "Your address now: Jordan (JO). The lookup service has no answer for it yet."],
  ["Block, an address inside", ticked({ mode: "block" }),
   "Your address now: Jordan (JO). The lookup service has no answer for it yet."],
  ["Block, an address outside", ticked({ mode: "block", countries: [FR], time_zone: "Europe/Paris" }),
   "Your address now: Jordan (JO). The lookup service has no answer for it yet."],
  ["an answer remembered", ticked({ your_address: address("JO", "Jordan (JO)", "DE", "Germany (DE)") }),
   "Your address now: Jordan (JO). The lookup service places it in Germany (DE)."],
  ["no country remembered", ticked({ your_address: address("JO", "Jordan (JO)", "none") }),
   "Your address now: Jordan (JO). The lookup service names no country for it."],
  ["a private network", ticked({ your_address: address("private", "a private network") }),
   "Your address now: a private network. The lookup service is never asked about a private network."],
];

describe("the switch off: the address has no lookup line", () => {
  test.each(CASES)("%s", async (_, body) => {
    const { sec, line } = await shown({ ...body, install_off: true });
    expect(within(sec).getByText(INSTALL_OFF)).toBeInTheDocument();
    expect(line).not.toContain("lookup service");
    expect(line).toMatch(/^Your address now: [^.]+\.$/);
  });
});

describe("the switch on: as before", () => {
  test.each(CASES)("%s", async (_, body, said) => {
    const { sec, line } = await shown(body);
    expect(within(sec).queryByText(INSTALL_OFF)).toBeNull();
    expect(line).toBe(said);
  });
});

describe("IPinfo's credit goes with an answer shown", () => {
  // no lookup service on this server now, an answer remembered: the credit is there for that answer only
  const remembered = ticked({ lookup: LOOKUP, lookup_service: false,
                              your_address: address("JO", "Jordan (JO)", "DE", "Germany (DE)") });
  test("the switch off: the answer is not said, and no credit", async () => {
    const { sec, line } = await shown({ ...remembered, install_off: true });
    expect(line).toBe("Your address now: Jordan (JO).");
    expect(paragraph(sec, CREDIT)).toBeNull();
  });
  test("the switch on: the answer and its credit", async () => {
    const { sec, line } = await shown(remembered);
    expect(line).toBe("Your address now: Jordan (JO). The lookup service places it in Germany (DE).");
    expect(paragraph(sec, CREDIT)).not.toBeNull();
  });
  test("the switch off with a service: the service's own line and its credit stay", async () => {
    const { sec } = await shown({ ...ticked({}), install_off: true });
    expect(paragraph(sec, "The lookup service (IPinfo Lite) is set up on this server.")).not.toBeNull();     // FX109
    expect(paragraph(sec, CREDIT)).not.toBeNull();
  });
});
