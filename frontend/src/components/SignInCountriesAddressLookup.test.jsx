// "Your address now" says only what is true of the lookup service (Phase 7b, review FX74 - the re-review's RF3; the
// console half of the portal card's twin). With the tick saved and nothing remembered for the address, the page
// said "The lookup service has no answer for it yet." - also where no answer ever comes, because the service is
// never asked about that address: a private network (never sent - lookup._special), an address this server
// cannot place or see, any address while this server has no service, and - under Alert - one the files put
// outside the trusted countries (the service is asked about it only under Block, at a sign-in - N325). A private
// network is said so in its own words; the others get no lookup line. Where it will be asked, "yet" stays.
// Driven through Manage -> Settings with the page's own fixtures; only fetch is replaced.
import { describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, SERVICE, LOOKUP, page, paragraph, section, setting } from "../test/signInCountries.jsx";

const NONE_YET = "The lookup service has no answer for it yet.";
const PRIVATE = "The lookup service is never asked about a private network.";
const address = (country, name) => ({ country, name, second: null, second_name: null });
const ticked = (extra) => ({ ...ALERT_JO, second_source: true, ...extra });

async function addressLine(body) {
  page({ [PAGE]: { body } });
  const sec = await section();
  const line = [...sec.querySelectorAll("p")].find((p) => p.textContent.startsWith("Your address now"));
  return line.textContent;
}

describe("never asked: no promise of an answer", () => {
  test("a private network - said in its own words", async () => {
    expect(await addressLine(ticked({ your_address: address("private", "a private network") })))
      .toBe(`Your address now: a private network. ${PRIVATE}`);
  });

  test.each([
    ["an address outside the trusted countries, under Alert", ticked({ your_address: address("FR", "France (FR)") })],
    ["an address no registry places, under Alert", ticked({ your_address: address("unknown", "an unknown country") })],
    ["an address this server cannot see", ticked({ your_address: address(null, null) })],
    ["an address this server cannot see, under Block too", ticked({ mode: "block", your_address: address(null, null) })],
    ["any address, with no lookup service on this server now", ticked({ lookup: LOOKUP, lookup_service: false })],
  ])("%s: no lookup line", async (_, body) => {
    const line = await addressLine(body);
    expect(line).not.toContain("lookup service");
    expect(line).toMatch(/^Your address now: [^.]+\.$/);
  });
});

describe("asked: the answer may come yet", () => {
  test.each([
    ["an address inside the trusted countries", ticked({ your_address: address("JO", "Jordan (JO)") })],
    ["an address outside them, under Block (asked at a sign-in from it)",
     ticked({ mode: "block", your_address: address("FR", "France (FR)") })],
    ["an address no registry places, under Block", ticked({ mode: "block",
                                                           your_address: address("unknown", "an unknown country") })],
  ])("%s", async (_, body) => {
    expect(await addressLine(body)).toContain(NONE_YET);
  });

  test("an answer remembered is said whatever the address - with no service now too", async () => {
    const remembered = { country: "FR", name: "France (FR)", second: "DE", second_name: "Germany (DE)" };
    expect(await addressLine(ticked({ your_address: remembered, lookup: LOOKUP, lookup_service: false })))
      .toBe("Your address now: France (FR). The lookup service places it in Germany (DE).");
  });

  test("without the tick saved: no lookup line, as before", async () => {
    page({ [PAGE]: { body: setting({ ...ALERT_JO, lookup: SERVICE, your_address: address("private", "a private network") }) } });
    expect(paragraph(await section(), "Your address now: a private network.")).not.toBeNull();
  });
});
