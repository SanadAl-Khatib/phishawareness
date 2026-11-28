// The country picker's lists keep their list semantics (Phase 7b, review FX42 - A7; N459, as 7a's A5 - N101,
// N106): both are unbulleted (`.plain-list`, list-style none), and WebKit drops the list role of such a `ul`, so
// VoiceOver gives no "list, 2 items" for the countries listed or for the matches. The role is said outright,
// as the console's other unbulleted lists say it (sec-list, allowances, the recovery codes).
import React, { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import CountryPicker from "./CountryPicker.jsx";

function Picker() {
  const [chosen, setChosen] = useState(["FR", "DE"]);
  return <CountryPicker legend="Countries" chosen={chosen} onChange={setChosen} />;
}

test("the countries listed and the matches are lists - said outright", async () => {
  render(<Picker />);
  const user = userEvent.setup();
  const group = screen.getByRole("group", { name: "Countries" });
  await user.type(within(group).getByLabelText("Find a country by name or code"), "ital");
  const lists = group.querySelectorAll("ul");
  expect(lists).toHaveLength(2);                        // the countries listed, then the matches
  lists.forEach((ul) => expect(ul).toHaveAttribute("role", "list"));
  expect(within(lists[0]).getAllByRole("listitem")).toHaveLength(2);
  expect(within(lists[1]).getByRole("checkbox", { name: "Italy (IT)" })).toBeInTheDocument();
});
