// Phase 9c, F-a (N3538; the fifth adversarial check's k8a-2): a time of an answer must be of a day that exists. The
// engine rolls an impossible day on - Date.parse("2026-02-31T05:00:00Z") is 3 March - so api.js's `aTime` let such a
// value pass the shape checks and the screen drew another day; `aDay` refused it already. Only fetch is replaced.
import { describe, expect, test } from "vitest";
import { aTime, listOrganisations } from "./api.js";
import { getAIProvider } from "./aiApi.js";
import { GET, ORGS_READ, ROOT, STATUS } from "./test/aiProvider.js";
import { fakeServer, signIn } from "./test/server.js";

describe("a time is of a day that exists (N3538)", () => {
  // as the backend writes one (FastAPI's TZDateTime: the offset, microseconds when there are any) and by hand: the
  // leap days of 2024 and 2000, a year's last evening west of UTC (already the next year in UTC)
  test.each(["2026-12-20T05:01:00Z", "2026-12-20T05:01:00+00:00", "2026-12-20T05:01:00.123456+00:00",
             "2024-02-29T00:00:00Z", "2000-02-29T12:00:00+03:00", "2026-12-31T23:30:00-05:00", "2026-12-20"])(
    "%s is one", (v) => expect(aTime(v)).toBe(true));

  // by hand: February has 28 days in 2026 and in 2100 (a century not divided by 400), April and November 30
  test.each(["2026-02-31T05:00:00Z", "2026-02-29T05:00:00Z", "2100-02-29T05:00:00Z", "2026-04-31T05:00:00+00:00",
             "2026-11-31T23:59:59.999999+00:00", "2026-02-30", "2026-13-01T05:00:00Z", "2026-00-10T05:00:00Z",
             "2026-01-00T05:00:00Z", "2026-01-32T05:00:00Z", "2026-12-20T25:00:00Z", "Feb 31 2026", "31",
             "yesterday", "", null, undefined, 1766207000000, {}])("%s is none", (v) => expect(aTime(v)).toBe(false));

  test("an answer that holds one is not taken for what it should be: a read that failed, never another day", async () => {
    signIn(ROOT);
    const day = "2026-02-31T05:00:00Z";
    fakeServer({ [GET]: [{ body: STATUS }, { body: { ...STATUS, key_set_at: day } },
                         { body: { ...STATUS, last_test: { ...STATUS.last_test, at: day } } },
                         { body: { ...STATUS, updated_at: day } }],
                 [ORGS_READ]: { body: [{ id: "t1", name: "Acme", created_at: day, users: 1, invited: 0, employees: 2 }] } });
    await expect(getAIProvider()).resolves.toEqual(STATUS);
    for (const read of [getAIProvider, getAIProvider, getAIProvider, listOrganisations]) {
      await expect(read()).rejects.toThrow("The server did not answer properly (200) - try again in a moment.");
    }
  });
});
