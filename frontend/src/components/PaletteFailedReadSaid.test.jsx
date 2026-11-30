// Phase 8's fix round, A-6: the command palette's failed reads are said, not only seen. The focus stays in the field
// (a combobox), so a note under the list is never read: a failed read's note is a status region - said once, as it
// fails, with nothing typed too; the same element the eye sees (said once in a read-through, too). A read on its way
// ("Loading people...") is not said: that is only noise at the palette's opening.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const M = "/api/v1/tenants/t1/manage";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const PEOPLE_FAILED = "Couldn't load people: The scores are being recomputed.";
const CAMPAIGNS_FAILED = "Couldn't load campaigns: Not now.";
const palette = () => screen.queryByRole("dialog", { name: "Search the console" });

async function open(routes) {
  window.history.replaceState(null, "", "/");
  signIn(ANA);
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${M}/campaigns`]: { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  await user.keyboard("{Control>}k{/Control}");
  return user;
}

describe("the palette's failed reads are said (A-6)", () => {
  test("a failed read is a status region - said with nothing typed; the one element the eye sees", async () => {
    await open({ [`GET ${D}/employees`]: { status: 503, body: { detail: "The scores are being recomputed." } } });
    const region = await within(palette()).findByRole("status");
    await waitFor(() => expect(region).toHaveTextContent(PEOPLE_FAILED));
    expect(region).toHaveAttribute("aria-live", "polite");
    expect(within(palette()).getAllByText(PEOPLE_FAILED)).toEqual([region]);
    expect(region).toHaveClass("palette-note");
  });

  test("each failure is said once: a later failure has its own region, the first is not said again", async () => {
    const campaigns = deferred();
    await open({ [`GET ${D}/employees`]: { status: 503, body: { detail: "The scores are being recomputed." } },
                 [`GET ${M}/campaigns`]: () => campaigns.promise });
    const people = await within(palette()).findByRole("status");
    await waitFor(() => expect(people).toHaveTextContent(PEOPLE_FAILED));
    await act(async () => { campaigns.resolve({ status: 503, body: { detail: "Not now." } }); });
    await waitFor(() => expect(within(palette()).getAllByRole("status")).toHaveLength(2));
    const [first, second] = within(palette()).getAllByRole("status");
    expect(first).toBe(people);
    expect(first.textContent).toBe(PEOPLE_FAILED);
    await waitFor(() => expect(second.textContent).toBe(CAMPAIGNS_FAILED));
  });

  test("a read on its way is not said", async () => {
    const people = deferred();
    await open({ [`GET ${D}/employees`]: () => people.promise });
    const loading = within(palette()).getByText("Loading people...");
    expect(loading.closest("[aria-live], [role='status'], [role='alert']")).toBeNull();
    expect(within(palette()).queryByRole("status")).toBeNull();
    await act(async () => { people.resolve({ body: [] }); });
  });
});
