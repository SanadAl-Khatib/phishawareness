// An allowance on an entry whose country was unknown reads "an unknown country" (Phase 7b, review FX79 - the
// re-review's O2; the console half). "These countries only" on such an entry keeps ["unknown"] (the servers pin
// it), and the console's Allowed list put that code in words through countryName - "Allowed from unknown until
// ..." - where the server's name_of says "an unknown country" (and "a private network" for its other special
// answer). countryName now says them as name_of does; a code the table does not hold is still said as itself, and
// a code that is a property name of plain objects reads nothing inherited. Only fetch is replaced.
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { countryName } from "../signIns.js";
import { fakeServer, signIn } from "../test/server.js";

describe("countryName says a code as the server's name_of does", () => {
  test.each([
    ["unknown", "an unknown country"],
    ["private", "a private network"],
    ["FR", "France (FR)"],
    ["ZZ", "ZZ"],
    ["constructor", "constructor"],
    ["toString", "toString"],
  ])("%s -> %s", (code, said) => {
    expect(countryName(code)).toBe(said);
  });
});

test.each([
  [["unknown"], "Allowed from an unknown country until the end of 28 November 2026 - by boss@example.test."],
  [["FR", "unknown"], "Allowed from France (FR) and an unknown country until the end of 28 November 2026 - by "
    + "boss@example.test."],
])("the Allowed list: %j", async (countries, said) => {
  const unknown = { code: "unknown", name: "an unknown country" };
  signIn({ email: "admin@example.test", role: "org_admin" });
  fakeServer({ "GET /api/v1/review": { body: { entries: [{ id: "e1", account: "ana@example.test", role: "operator",
    organisation: "Contoso", kind: "blocked_country", high: true, app: "console", browser: "Firefox",
    network: "3.200.1.0/24", at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: "2026-11-18T09:00:00Z",
    reviewed_by: "boss@example.test", note: null, country: { files: unknown, lookup: null, outside: [unknown] },
    allowances: [{ id: "a1", scope: "listed", countries, until: "2026-11-28T23:00:00Z",
                   granted_by: "boss@example.test" }] }] } } });
  render(<ReviewList role="org_admin" />);
  const row = (await screen.findByText("ana@example.test")).closest("li");
  expect(row.querySelector("ul.allowances li span")).toHaveTextContent(said);
});
