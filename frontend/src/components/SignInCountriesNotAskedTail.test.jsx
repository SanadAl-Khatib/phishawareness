// Point 9 of the user's Gate 2 answer F1 (N646): where the console says that the lookup service could not be asked N
// times yesterday, the sentence ends "- those sign-ins and signed-in sessions were checked with the registry files
// only." - a running session's country check asks the service too, and when it cannot be asked the registry files
// decide for it as for a sign-in. The same words as the servers' (agent S). Driven through Manage -> Settings with
// the page's own fixtures; only fetch is replaced.
import { describe, expect, test } from "vitest";
import { ALERT_JO, PAGE, SERVICE, page, section } from "../test/signInCountries.jsx";
import { localDateTime } from "../time.js";

const LAST = "2026-11-17T08:30:00Z";
const TAIL = "- those sign-ins and signed-in sessions were checked with the registry files only.";
async function stateLine(lookup) {
  page({ [PAGE]: { body: { ...ALERT_JO, lookup } } });
  const sec = await section();
  return [...sec.querySelectorAll("p")].find((p) => p.textContent.startsWith("The lookup service (")).textContent;
}

describe("the lookup's misses of yesterday say the sign-ins and the signed-in sessions (point 9, N646)", () => {
  test.each([
    ["once", 1, "1 time"],
    ["three times", 3, "3 times"],
  ])("missed %s", async (_, n, times) => {
    expect(await stateLine({ ...SERVICE, last_answer: LAST, not_asked_yesterday: n })).toBe(
      `The lookup service (IPinfo Lite): Its last answer came ${localDateTime(LAST)}. Yesterday (UTC) it could not be `
      + `asked ${times} ${TAIL}`);
  });

  test("none missed: as before", async () => {
    expect(await stateLine(SERVICE)).toBe(
      "The lookup service (IPinfo Lite): It has not answered yet. Yesterday (UTC) it could be asked every time.");
  });
});
