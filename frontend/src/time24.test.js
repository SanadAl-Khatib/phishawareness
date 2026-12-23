import process from "node:process";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { localClock, localDate, localDateTime, localTime } from "./time.js";

// Phase 8, N1138 (the user, 30 Nov): the console writes every time of day in 24 hours, as the portal does ("04:03",
// never "3:52 AM"); just after midnight is "00:05", never "24:05" or "12:05 AM". The time is still written in the
// viewer's own language (review FX96: nothing here hangs on the machine's language) - so what is checked holds in
// any: the language's own words for the two halves of the day never appear, and the hours are the language's own
// digits of 16 and 0, never of 24 or 12. The date and its order are unchanged.
const DAY_HALVES = (() => {
  const twelve = new Intl.DateTimeFormat(undefined, { hour: "numeric", hourCycle: "h12", timeZone: "UTC" });
  return [Date.UTC(2026, 10, 30, 3), Date.UTC(2026, 10, 30, 15)]
    .map((ms) => twelve.formatToParts(ms).find((p) => p.type === "dayPeriod")?.value).filter(Boolean);
})();
const digits = (n) => new Intl.NumberFormat(undefined, { minimumIntegerDigits: 2, useGrouping: false }).format(n);
const MIDNIGHT = "2026-11-30T00:05:00Z";
const EARLY = "2026-11-30T04:03:00Z";
const AFTERNOON = "2026-11-30T16:30:00Z";

describe("every time of day in 24 hours (N1138)", () => {
  const before = process.env.TZ;
  beforeEach(() => { process.env.TZ = "UTC"; });
  afterEach(() => { process.env.TZ = before; });

  test("the language has words for the two halves of the day - the checks below look for them", () => {
    expect(DAY_HALVES).toHaveLength(2);
  });

  test.each([["just after midnight", MIDNIGHT], ["early morning", EARLY], ["afternoon", AFTERNOON]])(
    "a time alone, %s: the language's own short time, in 24 hours", (_, at) => {
      const shown = localTime(at);
      expect(shown).toBe(new Intl.DateTimeFormat(undefined, { timeStyle: "short", hourCycle: "h23", timeZone: "UTC" })
        .format(new Date(at)));
      for (const half of DAY_HALVES) expect(shown).not.toContain(half);
    });

  // to the second: a local run's signals come seconds apart (Phase 9c, R10-c)
  test.each([["just after midnight", "2026-11-30T00:05:09Z"], ["afternoon", "2026-11-30T16:30:41Z"]])(
    "a time to the second, %s: the language's own, in 24 hours", (_, at) => {
      const shown = localClock(at);
      expect(shown).toBe(new Intl.DateTimeFormat(undefined, { timeStyle: "medium", hourCycle: "h23", timeZone: "UTC" })
        .format(new Date(at)));
      expect(shown).toContain(digits(Number(at.slice(17, 19))));
      expect(shown).toContain(digits(Number(at.slice(11, 13))));
      for (const half of DAY_HALVES) expect(shown).not.toContain(half);
      expect(localClock(null)).toBe("");
    });

  test.each([["just after midnight", MIDNIGHT], ["afternoon", AFTERNOON]])(
    "a date and time, %s: the same date as before, the same clock as a time alone", (_, at) => {
      const shown = localDateTime(at);
      expect(shown).toContain(localDate(at));
      expect(shown).toContain(localTime(at));
      for (const half of DAY_HALVES) expect(shown).not.toContain(half);
      expect(shown).toBe(new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short",
                                                              hourCycle: "h23", timeZone: "UTC" })
        .format(new Date(at)));
    });

  test("the afternoon is hour 16", () => {
    expect(localTime(AFTERNOON)).toContain(digits(16));
    expect(localDateTime(AFTERNOON)).toContain(digits(16));
  });

  test("just after midnight is hour 0 - never 24, never 12", () => {
    for (const shown of [localTime(MIDNIGHT), localDateTime(MIDNIGHT)]) {
      expect(shown).not.toContain(digits(24));
      expect(shown).not.toContain(digits(12));
    }
  });
});
