// An entry's buttons on "To review" are described by the entry's own words (Phase 7b, review FX44 - A9; N461).
// "Mark reviewed" and "Allow until" are described by the entry (`.sec-what`); its active allowances - each with
// its own Remove - sat inside that text, so "Allow until" ended "... - by boss@example.test. Remove" (the name
// of another button, once per allowance). The allowances now follow the entry's buttons, on a line of their own
// (as the portal page has them), each Remove still described by its own allowance. Only fetch is replaced; the
// layout is read from styles.css itself, as reflow.test.js does.
import React from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";

const US = { code: "US", name: "United States (US)" };
const UNTIL = "2026-11-25T23:00:00Z";
const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] },
  allowances: [{ id: "a1", scope: "listed", countries: ["US", "CA"], until: UNTIL, granted_by: "boss@example.test" },
               { id: "a2", scope: "any", countries: null, until: UNTIL, granted_by: "cy@example.test" }] };

async function row() {
  signIn({ email: "admin@example.test", role: "org_admin" });
  fakeServer({ "GET /api/v1/review": { body: { entries: [ENTRY] } } });
  render(<ReviewList role="org_admin" />);
  return (await screen.findByText("ana@example.test")).closest("li");
}

describe("an entry with active allowances", () => {
  test.each(["Mark reviewed", "Allow until"])("%s is described by the entry's own words - no allowance, no other "
    + "button's Remove", async (name) => {
    const button = within(await row()).getByRole("button", { name });
    expect(button).toHaveAccessibleDescription(expect.stringContaining("ana@example.test"));
    expect(button).toHaveAccessibleDescription(
      expect.stringContaining("Stopped: a sign-in from outside the trusted countries"));
    expect(button).toHaveAccessibleDescription(expect.stringContaining("Where: United States (US)."));
    expect(button).not.toHaveAccessibleDescription(expect.stringContaining("Allowed from"));
    expect(button).not.toHaveAccessibleDescription(expect.stringContaining("Remove"));
  });

  test("each Remove is described by its own allowance", async () => {
    const removes = within(await row()).getAllByRole("button", { name: "Remove" });
    expect(removes).toHaveLength(2);
    expect(removes[0]).toHaveAccessibleDescription(/^Allowed from United States \(US\) and Canada \(CA\) until .+ - by boss@example\.test\.$/);
    expect(removes[1]).toHaveAccessibleDescription(/^Allowed from any country until .+ - by cy@example\.test\.$/);
  });

  test("the allowances stay with their entry - after its buttons, outside the words that describe them", async () => {
    const item = await row();
    const allowances = item.querySelector("ul.allowances");
    expect(allowances).toHaveAttribute("role", "list");
    expect(allowances.parentElement).toBe(item);
    expect(item.lastElementChild).toBe(allowances);           // after "Mark reviewed" and "Allow until"
    expect(item.querySelector(".sec-what ul")).toBeNull();
  });
});

// The allowances' line in styles.css: a whole row of the entry under its text and buttons; at 320 px a long
// address breaks anywhere and Remove wraps under its allowance (WCAG 1.4.10).
const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
const rulesFor = (selector) => [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)]
  .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");

test("the allowances are a line of their own under the entry, and wrap at 320 px", () => {
  const list = rulesFor(".sec-item > .allowances");
  expect(list).toMatch(/flex:\s*1 1 100%/);
  expect(list).toMatch(/list-style:\s*none/);
  expect(list).toMatch(/overflow-wrap:\s*anywhere/);
  expect(list).toMatch(/min-width:\s*0/);
  expect(rulesFor(".sec-item > .allowances li")).toMatch(/flex-wrap:\s*wrap/);
  expect(rulesFor(".sec-item > .allowances li > span")).toMatch(/min-width:\s*0/);
});
