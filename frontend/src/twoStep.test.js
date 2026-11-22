// What the screens of two-step sign-in say about a refused code, and until
// when a sign-in can be finished (Phase 6b).
import { describe, expect, test } from "vitest";
import { ApiError } from "./api.js";
import { localDateTime, localTime } from "./time.js";
import { checkedAgain, codesLeftText, finishBy, keyWaitsUntil, looksLikeAppCode, refusalText } from "./twoStep.js";

const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const UNTIL = "2026-10-10T20:15:00+00:00";
const refused = (status, message, more) => new ApiError(status, message, more);

describe("a refused code", () => {
  test.each([
    [4, `${WRONG} 4 tries left.`],
    [2, `${WRONG} 2 tries left.`],
    [1, `${WRONG} 1 try left.`],
  ])("a wrong one at a sign-in says how many tries are left (%i)", (triesLeft, said) => {
    expect(refusalText(refused(401, WRONG, { code: "wrong_code", triesLeft }))).toBe(said);
  });

  test("a wrong one where tries are not counted per sign-in is just the server's sentence", () => {
    expect(refusalText(refused(403, WRONG, { code: "wrong_code" }))).toBe(WRONG);
  });

  test("a wrong recovery code is said in its own words - the server's speak of the app", () => {
    expect(refusalText(refused(401, WRONG, { code: "wrong_code", triesLeft: 3 }), { recovery: true }))
      .toBe("That recovery code is not right - check it and type it again. 3 tries left.");
    expect(refusalText(refused(403, WRONG, { code: "wrong_code" }), { recovery: true }))
      .toBe("That recovery code is not right - check it and type it again.");
  });

  test("a locked account says from when - local time - its codes are checked again", () => {
    const soon = new Date(Date.now() + 60_000).toISOString();
    expect(refusalText(refused(429, LOCKED, { code: "locked", until: soon })))
      .toBe(`${LOCKED} Try again after ${checkedAgain(soon)}.`);
    expect(checkedAgain(soon)).not.toBe("");
  });

  test("a lock that ends on another day says the date too", () => {
    const later = new Date(Date.now() + 30 * 3600_000).toISOString();      // never today
    expect(refusalText(refused(429, LOCKED, { code: "locked", until: later })))
      .toBe(`${LOCKED} Try again after ${localDateTime(later)}.`);
  });

  // a lock can last a day (review S1): the time alone would not say which day
  const on = (day, hour, minute) => new Date(2026, 9, day, hour, minute);      // local time
  test("a lock that ends today is told by its time", () => {
    const until = on(10, 20, 15).toISOString();
    expect(checkedAgain(until, on(10, 0, 0))).toBe(localTime(until));
    expect(checkedAgain(until, on(10, 20, 14))).toBe(localTime(until));
  });

  test("one that ends on another day is told with its date", () => {
    const until = on(11, 0, 5).toISOString();
    expect(checkedAgain(until, on(10, 23, 50))).toBe(localDateTime(until));
    expect(localDateTime(until)).not.toBe(localTime(until));
    expect(checkedAgain(on(10, 9, 0).toISOString(), on(9, 9, 0))).toBe(localDateTime(on(10, 9, 0).toISOString()));
  });

  test.each([[null], [undefined], [""], ["not a time"]])("no usable time (%s): nothing", (until) => {
    expect(checkedAgain(until, on(10, 9, 0))).toBe("");
  });

  test.each([[null], ["not a time"]])("a lock without a usable time (%s) just says it", (until) => {
    expect(refusalText(refused(429, LOCKED, { code: "locked", until }))).toBe(LOCKED);
  });

  test("the lock's sentence is the same whichever kind of code was typed", () => {
    expect(refusalText(refused(429, LOCKED, { code: "locked", until: UNTIL }), { recovery: true }))
      .toBe(`${LOCKED} Try again after ${checkedAgain(UNTIL)}.`);
  });

  test.each([
    ["a rate limit", refused(429, "rate limit exceeded - try again shortly")],
    ["nothing waiting", refused(409, "There is nothing to confirm yet.", { code: "no_secret" })],
    ["no connection", refused(0, "The server cannot be reached - check the connection and try again.")],
    ["a refusal that only looks like one", refused(429, "Slow down.", { triesLeft: 3, until: UNTIL })],
  ])("any other refusal (%s) is its sentence as it is", (_name, e) => {
    expect(refusalText(e)).toBe(e.message);
    expect(refusalText(e, { recovery: true })).toBe(e.message);
  });
});

describe("which kind of code was typed (review FX3)", () => {
  test.each([["123456"], ["123 456"], [" 1 2 3 4 5 6 "], ["١٢٣٤٥٦"]])("%s is an authenticator app's code", (typed) => {
    expect(looksLikeAppCode(typed)).toBe(true);
  });

  test.each([["12345"], ["1234567"], ["12345a"], ["abcdef"], ["ABCD-EFGH-JKLM-NPQR"], ["123-456"], [""], ["   "]])(
    "'%s' is not - where either kind is taken, it is a recovery code", (typed) => {
      expect(looksLikeAppCode(typed)).toBe(false);
    });
});

describe("until when a sign-in can be finished", () => {
  test("is said in local time", () => {
    expect(finishBy({ expires_at: UNTIL }))
      .toBe(`Finish by ${localTime(UNTIL)} - after that, sign in again with your password.`);
  });

  test.each([[undefined], [null], ["soon"]])("a step without a usable time (%s) says nothing", (expires_at) => {
    expect(finishBy({ expires_at })).toBe("");
  });
});

describe("until when the new app's key waits (review FX15)", () => {
  test("is said in local time", () => {
    expect(keyWaitsUntil(UNTIL))
      .toBe(`Finish by ${localTime(UNTIL)} - after that, the key no longer works and you start again.`);
  });

  test.each([[undefined], [null], ["soon"]])("a key without a usable time (%s) says nothing", (until) => {
    expect(keyWaitsUntil(until)).toBe("");
  });
});

describe("how many recovery codes are left", () => {
  const NUDGE = "Make new ones - without one, a lost phone locks you out until an administrator resets your "
    + "two-step sign-in.";
  test.each([
    [10, "You have 10 recovery codes left."],
    [3, "You have 3 recovery codes left."],
    [2, `You have 2 recovery codes left. ${NUDGE}`],
    [1, `You have 1 recovery code left. ${NUDGE}`],
    [0, `You have no recovery codes left. ${NUDGE}`],
  ])("%i: said in words - and from two down, to make new ones", (n, said) => {
    expect(codesLeftText(n)).toBe(said);
  });
});
