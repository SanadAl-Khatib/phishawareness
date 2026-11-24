// "<Country> added." does not outlive what was done after it (Phase 7b, review FX93 - the re-review's RF2-4; N628).
// The picker's line under the search says which country a match ticked added (FX38); a tick or an untick made in
// the list itself then left it on screen - "Germany (DE) added." with Germany unticked, while the count line said
// one fewer. Now such a tick or untick empties the "added" line - the count line already says the new count, as
// the portal page's twin rewrites its own. What the search found is the search's, and stays: an in-place tick
// changes no match. The picker is driven as its forms use it (the chosen codes held by the parent).
import React, { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import CountryPicker from "./CountryPicker.jsx";

const FIND = "Find a country by name or code";
function Picker({ start }) {
  const [chosen, setChosen] = useState(start);
  return <CountryPicker legend="Countries" chosen={chosen} onChange={setChosen} />;
}
function picker(start) {
  render(<Picker start={start} />);
  const group = screen.getByRole("group", { name: "Countries" });
  // the two polite lines: what the search found or the match just ticked, then the count
  const lines = () => [...group.querySelectorAll('[aria-live="polite"]')].map((r) => r.textContent.trim());
  const box = (name) => within(group).getByRole("checkbox", { name });
  return { lines, box, search: within(group).getByLabelText(FIND), user: userEvent.setup() };
}

describe("a tick or an untick in the list itself empties the added line", () => {
  test("the country just added, unticked again: no 'added' line, the count one fewer", async () => {
    const { lines, box, search, user } = picker(["FR"]);
    await user.type(search, "germ");
    await user.click(box("Germany (DE)"));
    expect(lines()).toEqual(["Germany (DE) added.", "2 chosen - at most 30."]);
    await user.click(box("Germany (DE)"));                  // now in the list above
    expect(box("Germany (DE)")).not.toBeChecked();
    expect(lines()).toEqual(["", "1 chosen - at most 30."]);
  });

  test("another country unticked in the list: the added line goes too - it is not the last thing done", async () => {
    const { lines, box, search, user } = picker(["FR"]);
    await user.type(search, "germ");
    await user.click(box("Germany (DE)"));
    await user.click(box("France (FR)"));
    expect(lines()).toEqual(["", "1 chosen - at most 30."]);
  });

  test("a box ticked again in the list: nothing said in the line, the count says it", async () => {
    const { lines, box, search, user } = picker(["FR"]);
    await user.type(search, "germ");
    await user.click(box("Germany (DE)"));
    await user.click(box("France (FR)"));
    await user.click(box("France (FR)"));
    expect(box("France (FR)")).toBeChecked();
    expect(lines()).toEqual(["", "2 chosen - at most 30."]);
  });
});

describe("what the search found stays", () => {
  test("an untick in the list while the search's line shows: the line stays, the count changes", async () => {
    const { lines, box, search, user } = picker(["FR", "IT"]);
    await user.type(search, "germ");
    expect(lines()).toEqual(["1 country matches.", "2 chosen - at most 30."]);
    await user.click(box("Italy (IT)"));
    expect(lines()).toEqual(["1 country matches.", "1 chosen - at most 30."]);
  });

  test("added, then a new search, then an untick in the list: the new search's line stays", async () => {
    const { lines, box, search, user } = picker(["FR"]);
    await user.type(search, "germ");
    await user.click(box("Germany (DE)"));
    await user.clear(search);
    await user.type(search, "ital");
    expect(lines()).toEqual(["1 country matches.", "2 chosen - at most 30."]);
    await user.click(box("France (FR)"));
    expect(lines()).toEqual(["1 country matches.", "1 chosen - at most 30."]);
  });
});
