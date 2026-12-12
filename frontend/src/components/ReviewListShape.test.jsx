// A broken allowance in the "To review" list's answer never blanks the console (Phase 7b, review FX90 - the
// re-review's RF2-1; FX47's rule, N556). FX66's `lastDayOf` threw ("Invalid time value") for an allowance whose
// `until` it could not read, while the list was drawn - and the console has no error boundary: the whole page went
// blank, on every visit. Now `getReview` takes an answer that would throw while it is drawn as a failed read - an
// entry that is no object, allowances that are not a list, an allowance with no `until` that is a time, or whose
// `countries` are not a list - the list's own line says "Could not load the list: ..." with Try again; a proper
// answer is drawn as before (allowances or countries none). And `lastDayOf` answers "" for an instant it cannot
// read, as time.js does. Only fetch is replaced.
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { lastDayOf } from "../orgDays.js";
import { fakeServer, signIn } from "../test/server.js";

const US = { code: "US", name: "United States (US)" };
const entry = (extra = {}) => ({ id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] }, allowances: [], time_zone: null, ...extra });
const allowance = (extra = {}) => ({ id: "a1", scope: "listed", countries: ["US"], until: "2026-11-29T00:00:00Z",
  granted_by: "boss@example.test", ...extra });
const FAILED = "Could not load the list: The server did not answer properly (200) - try again in a moment.";

function list(entries) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  fakeServer({ "GET /api/v1/review": { body: { entries } } });
  render(<ReviewList role="org_admin" />);
}
const allowedLine = async () => (await screen.findByText("ana@example.test"))
  .closest("li").querySelector("ul.allowances li span");

describe("an answer that would throw while the list is drawn is a failed read - the console stays", () => {
  const without = (key) => { const a = allowance(); delete a[key]; return a; };
  test.each([
    ["an entry that is no object", [null]],
    ["allowances that are not a list", [entry({ allowances: "a1" })]],
    ["an allowance that is no object", [entry({ allowances: [null] })]],
    ["an allowance whose until is null", [entry({ allowances: [allowance({ until: null })] })]],
    ["an allowance whose until is not a time", [entry({ allowances: [allowance({ until: "soon" })] })]],
    ["an allowance with no until", [entry({ allowances: [without("until")] })]],
    ["an allowance whose until is a number", [entry({ allowances: [allowance({ until: 5 })] })]],
    ["an allowance whose countries are a text", [entry({ allowances: [allowance({ countries: "US" })] })]],
    ["an allowance whose countries are an object", [entry({ allowances: [allowance({ countries: {} })] })]],
    ["the second entry's allowance broken", [entry(), entry({ id: "e2", account: "ben@example.test",
                                                              allowances: [allowance({ until: "soon" })] })]],
    ["an entry's second allowance broken", [entry({ allowances: [allowance(),
                                                                 allowance({ id: "a2", until: "soon" })] })]],
  ])("%s", async (_, entries) => {
    list(entries);
    expect(await screen.findByText(FAILED)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the sign-in watch noticed" })).toBeInTheDocument();   // RA9
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText("ana@example.test")).toBeNull();
  });
});

describe("a proper answer is drawn as before", () => {
  test.each([
    ["no allowances field (an entry without any)", entry({ allowances: undefined })],
    ["allowances null", entry({ allowances: null })],
  ])("%s: the entry, no allowance line", async (_, e) => {
    list([e]);
    expect(await screen.findByText("ana@example.test")).toBeInTheDocument();
    expect(document.querySelector("ul.allowances")).toBeNull();
    expect(screen.queryByText(/Could not load the list/)).toBeNull();
  });
  test.each([
    ["listed countries", allowance(), "Allowed from United States (US) until the end of 28 November 2026 - by "
      + "boss@example.test."],
    ["any country, countries null", allowance({ scope: "any", countries: null }), "Allowed from any country until "
      + "the end of 28 November 2026 - by boss@example.test."],
    ["any country, no countries field", (() => { const a = allowance({ scope: "any" }); delete a.countries; return a; })(),
     "Allowed from any country until the end of 28 November 2026 - by boss@example.test."],
  ])("an allowance of %s", async (_, a, said) => {
    list([entry({ allowances: [a] })]);
    expect(await allowedLine()).toHaveTextContent(said);
    expect(screen.queryByText(/Could not load the list/)).toBeNull();
  });
});

describe("lastDayOf answers nothing for an instant it cannot read, as time.js does", () => {
  test.each([["null", null], ["missing", undefined], ["not a time", "soon"], ["empty", ""]])(
    "%s: ''", (_, until) => {
      expect(lastDayOf(until, "Europe/Paris")).toBe("");
      expect(lastDayOf(until, null)).toBe("");
    });
  test("a real one is still its organisation's last day", () => {
    expect(lastDayOf("2026-11-28T23:00:00Z", "Europe/Paris")).toBe("28 November 2026");
    expect(lastDayOf("2026-11-29T00:00:00Z", null)).toBe("28 November 2026");
  });
});
