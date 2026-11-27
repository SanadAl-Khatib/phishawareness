// With this server's switch off (SIGN_IN_COUNTRIES=off) the lookup service's state line says no yesterday's count
// (Phase 7b, review FX109 - N627 completed; N728). No sign-in and no running session asks the service while the check
// is switched off, so "Yesterday (UTC) it could be asked every time." - or that it could not be asked N times - and
// "It has not answered yet." said nothing true. The line says that the service is set up on this server, and when
// it last answered, if it has. With the switch on the line is as before. Driven through Manage -> Settings with the
// page's own fixtures; only fetch is replaced.
import { describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, SERVICE, page, section } from "../test/signInCountries.jsx";
import { localDateTime } from "../time.js";

const LAST = "2026-11-17T08:30:00Z";
async function stateLine(body) {
  page({ [PAGE]: { body } });
  const sec = await section();
  const line = [...sec.querySelectorAll("p")].find((p) => p.textContent.startsWith("The lookup service ("));
  return { sec, line: line.textContent };
}

describe("the switch off: the service is set up - no count, no 'yet'", () => {
  test.each([
    ["it never answered, none missed", SERVICE, "The lookup service (IPinfo Lite) is set up on this server."],
    ["it never answered, 3 missed (before the switch)", { ...SERVICE, not_asked_yesterday: 3 },
     "The lookup service (IPinfo Lite) is set up on this server."],
    ["it answered, 1 missed", { ...SERVICE, last_answer: LAST, not_asked_yesterday: 1 },
     `The lookup service (IPinfo Lite) is set up on this server. Its last answer came ${localDateTime(LAST)}.`],
  ])("%s", async (_, lookup, said) => {
    const { sec, line } = await stateLine({ ...ALERT_JO, lookup, install_off: true });
    expect(line).toBe(said);
    expect(sec.textContent).not.toMatch(/Yesterday \(UTC\)/);
    expect(sec.textContent).not.toMatch(/has not answered yet/);
  });
});

describe("the switch on: as before", () => {
  test.each([
    ["it never answered, none missed", SERVICE,
     "The lookup service (IPinfo Lite): It has not answered yet. Yesterday (UTC) it could be asked every time."],
    ["it answered, 3 missed", { ...SERVICE, last_answer: LAST, not_asked_yesterday: 3 },
     `The lookup service (IPinfo Lite): Its last answer came ${localDateTime(LAST)}. Yesterday (UTC) it could not be `
     + "asked 3 times - those sign-ins and signed-in sessions were checked with the registry files only."],
  ])("%s", async (_, lookup, said) => {
    const { line } = await stateLine({ ...ALERT_JO, lookup });
    expect(line).toBe(said);
  });
});
