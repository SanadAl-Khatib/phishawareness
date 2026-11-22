import process from "node:process";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { localDate, localDateTime, localTime } from "./time.js";

// The server sends instants in UTC; the console shows them in the viewer's
// own time zone (Node honours a TZ change at run time).
describe("instants shown in the viewer's time zone", () => {
  const before = process.env.TZ;
  beforeEach(() => { process.env.TZ = "Asia/Tokyo"; });        // UTC+9, no daylight saving
  afterEach(() => { process.env.TZ = before; });

  test("a time of day", () => {
    const shown = localTime("2026-10-08T21:05:00+00:00");
    expect(shown).toMatch(/\b0?6:05\b/);
    expect(shown).not.toMatch(/21:05|9:05/);
  });

  test("a date and time - the date is the local one too", () => {
    const shown = localDateTime("2026-10-08T21:05:00Z");
    expect(shown).toMatch(/\b0?6:05\b/);
    expect(shown).toMatch(/\b9\b/);            // 9 October in Tokyo, still the 8th in UTC
    expect(shown).toMatch(/2026/);
  });

  test("a date alone - the local one", () => {
    const shown = localDate("2026-10-08T21:05:00Z");
    expect(shown).toMatch(/\b9\b/);
    expect(shown).toMatch(/2026/);
    expect(shown).not.toMatch(/6:05|21:05/);
  });

  test.each([null, undefined, "", "not a time"])("nothing to show for %s", (value) => {
    expect(localTime(value)).toBe("");
    expect(localDateTime(value)).toBe("");
    expect(localDate(value)).toBe("");
  });
});
