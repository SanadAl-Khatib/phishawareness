import process from "node:process";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { localDate, localDateTime, localTime, shortDay } from "./time.js";

// The server sends instants in UTC; the console shows them in the viewer's
// own time zone (Node honours a TZ change at run time).
// The expectations are the same instant in a zone named outright, in the
// viewer's own language (the runtime's default locale) - what time.js must
// show when that zone is the viewer's: they do not hang on the machine's
// language (review FX96 - "6:05", "9" and "2026" held only where times and
// dates are written so: not under fi-FI, ar-JO).
const inZone = (iso, timeZone, options) => new Intl.DateTimeFormat(undefined, { ...options, timeZone })
  .format(new Date(iso));
const TIME = { timeStyle: "short", hourCycle: "h23" };                    // 24 hours (N1138; time24.test.js)
const DATE = { dateStyle: "medium" };
const DATE_TIME = { dateStyle: "medium", timeStyle: "short", hourCycle: "h23" };

describe("instants shown in the viewer's time zone", () => {
  const before = process.env.TZ;
  beforeEach(() => { process.env.TZ = "Asia/Tokyo"; });        // UTC+9, no daylight saving
  afterEach(() => { process.env.TZ = before; });

  test("a time of day", () => {
    const at = "2026-10-08T21:05:00+00:00";
    expect(localTime(at)).toBe(inZone(at, "Asia/Tokyo", TIME));          // 06:05 in Tokyo
    expect(localTime(at)).not.toBe(inZone(at, "UTC", TIME));             // not UTC's 21:05
  });

  test("a date and time - the date is the local one too", () => {
    const at = "2026-10-08T21:05:00Z";
    const shown = localDateTime(at);
    expect(shown).toBe(inZone(at, "Asia/Tokyo", DATE_TIME));
    expect(shown).toContain(inZone(at, "Asia/Tokyo", DATE));              // 9 October in Tokyo,
    expect(shown).not.toContain(inZone(at, "UTC", DATE));                 // still the 8th in UTC
  });

  test("a date alone - the local one", () => {
    const at = "2026-10-08T21:05:00Z";
    const shown = localDate(at);
    expect(shown).toBe(inZone(at, "Asia/Tokyo", DATE));
    expect(shown).not.toBe(inZone(at, "UTC", DATE));
    expect(shown).not.toContain(inZone(at, "Asia/Tokyo", TIME));          // no time in it
  });

  test.each([null, undefined, "", "not a time"])("nothing to show for %s", (value) => {
    expect(localTime(value)).toBe("");
    expect(localDateTime(value)).toBe("");
    expect(localDate(value)).toBe("");
  });
});

// A trend's period (Phase 8, S13b): a calendar day, so no time zone may move it - the same in the viewer's own
// language, computed here, never assumed ("Jan 5" holds only where dates are written so).
describe("a calendar day, short", () => {
  const before = process.env.TZ;
  afterEach(() => { process.env.TZ = before; });
  const inUtc = (y, m, d) => new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" })
    .format(Date.UTC(y, m - 1, d));

  test.each(["Pacific/Kiritimati", "Pacific/Pago_Pago", "Asia/Tokyo"])("the day as written in %s too", (zone) => {
    process.env.TZ = zone;                                  // UTC+14, UTC-11, UTC+9
    expect(shortDay("2026-01-05")).toBe(inUtc(2026, 1, 5));
    expect(shortDay("2026-03-29")).toBe(inUtc(2026, 3, 29));
  });

  test("what cannot be read is shown as it came", () => {
    expect(shortDay("soon")).toBe("soon");
  });
});
