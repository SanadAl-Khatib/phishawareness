// What the country picker's search found, and a match ticked, are said (Phase 7b, review FX38 - A3; N455). A
// polite live region under the search - present from the start, so what appears in it is announced - says how
// many other countries match what is typed: "No other country matches that." when none, and when more match than
// are shown, that more of the name finds them. A match ticked joins the list above and the focus goes back to
// the search, so the box's own new state is not heard: the region says which country was added. The picker is
// driven as its forms use it (the chosen codes held by the parent); one test goes through "Allow until".
import React, { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import CountryPicker from "./CountryPicker.jsx";
import ReviewList from "./ReviewList.jsx";
import { NAMES } from "../countryNames.js";
import { fakeServer, signIn } from "../test/server.js";

const FIND = "Find a country by name or code";
// how many countries a search finds (by a code, or a part of a name) - the names table, as the picker reads it
const finding = (typed) => Object.keys(NAMES).filter((code) => code.toLowerCase() === typed
  || NAMES[code].toLowerCase().includes(typed)).length;

function Picker({ start }) {
  const [chosen, setChosen] = useState(start);
  return <CountryPicker legend="Countries" chosen={chosen} onChange={setChosen} />;
}
function picker(start = []) {
  render(<Picker start={start} />);
  const group = screen.getByRole("group", { name: "Countries" });
  // the live regions there before anything is typed
  const regions = [...group.querySelectorAll('[aria-live="polite"]')];
  return { group, regions, search: within(group).getByLabelText(FIND), user: userEvent.setup() };
}

describe("the picker's search", () => {
  test("how many countries match is said in a polite region present from the start - none, one, a few, and "
       + "more than are shown", async () => {
    const { group, regions, search, user } = picker();
    await user.type(search, "germ");
    const said = within(group).getByText("1 country matches.");
    expect(regions).toContain(said);                     // there from the start: what appears in it is announced
    expect(said).toHaveAttribute("aria-live", "polite");
    expect(said).toHaveAttribute("aria-atomic", "true");
    const few = finding("united");
    expect(few).toBeGreaterThan(1);
    expect(few).toBeLessThanOrEqual(12);
    await user.clear(search);
    await user.type(search, "united");
    expect(said).toHaveTextContent(`${few} countries match.`);
    expect(within(group).getAllByRole("checkbox")).toHaveLength(few);
    await user.clear(search);
    await user.type(search, "a");
    expect(finding("a")).toBeGreaterThan(12);
    expect(said).toHaveTextContent("12 shown - type more of the name to see the others.");
    expect(within(group).getAllByRole("checkbox")).toHaveLength(12);
    await user.clear(search);
    await user.type(search, "gremany");
    expect(said).toHaveTextContent("No other country matches that.");
    expect(within(group).queryAllByRole("checkbox")).toEqual([]);
    expect(within(group).getAllByText("No other country matches that.")).toHaveLength(1);       // said once
    await user.clear(search);
    expect(said).toBeEmptyDOMElement();                  // nothing typed: nothing to say
  });

  test("twelve that match are all shown, and said so; past twelve, more of the name finds the others", async () => {
    const { group, search, user } = picker();
    expect([finding("ur"), finding("ua")]).toEqual([12, 13]);
    await user.type(search, "ur");
    expect(within(group).getByText("12 countries match.")).toBeInTheDocument();
    expect(within(group).getAllByRole("checkbox")).toHaveLength(12);
    await user.clear(search);
    await user.type(search, "ua");
    expect(within(group).getByText("12 shown - type more of the name to see the others.")).toBeInTheDocument();
    expect(within(group).getAllByRole("checkbox")).toHaveLength(12);
  });

  test("a country listed already is no other match", async () => {
    const { group, regions, search, user } = picker(["FR"]);
    await user.type(search, "france");
    const said = within(group).getByText("No other country matches that.");
    expect(regions).toContain(said);
  });

  test("a match ticked is said - the focus is back in the search, and the count goes on", async () => {
    const { group, regions, search, user } = picker(["FR"]);
    await user.type(search, "germ");
    await user.click(within(group).getByRole("checkbox", { name: "Germany (DE)" }));
    expect(search).toHaveFocus();
    const said = within(group).getByText("Germany (DE) added.");
    expect(regions).toContain(said);
    // the count is said whole - not only its number, the one text node that changed
    const count = within(group).getByText("2 chosen - at most 30.");
    expect(regions).toContain(count);
    expect(count).toHaveAttribute("aria-atomic", "true");
    await user.type(search, "a");                       // "germa": typing again says what it finds
    expect(said).toHaveTextContent("No other country matches that.");
  });
});

test("Allow until's picker says them too", async () => {
  const US = { code: "US", name: "United States (US)" };
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  fakeServer({ "GET /api/v1/review": { body: { entries: [{
    id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso", kind: "blocked_country",
    high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24", at: "2026-11-18T08:15:00Z", count: 1,
    reviewed_at: null, reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] },
    allowances: [] }] } } });
  render(<ReviewList role="org_admin" />);
  const user = userEvent.setup();
  await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
    .getByRole("button", { name: "Allow until" }));
  const dialog = screen.getByRole("dialog");
  await user.click(within(dialog).getByRole("radio", { name: "Chosen countries" }));
  const group = within(dialog).getByRole("group", { name: "The countries to allow (1 to 30)" });
  const regions = [...group.querySelectorAll('[aria-live="polite"]')];
  await user.type(within(group).getByLabelText(FIND), "canad");
  expect(regions).toContain(within(group).getByText("1 country matches."));
  await user.click(within(group).getByRole("checkbox", { name: "Canada (CA)" }));
  expect(regions).toContain(within(group).getByText("Canada (CA) added."));
});
