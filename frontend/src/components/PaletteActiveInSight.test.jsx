// Phase 8's fix round, A-3 (the accessibility review of chat 53, WCAG 2.4.7): the command palette's active option is
// always in sight. The focus stays in the field (aria-activedescendant), so the browser never scrolls the list for the
// option the arrows reach: the palette brings it into view itself, the least scroll that shows it ({ block:
// "nearest" }, as the WAI-ARIA authoring guide's combobox) - down past the box's foot, and round from the first to the
// last. jsdom draws nothing and has no scrollIntoView: it is replaced, and what it was asked is read.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = (id, name) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
// changed on purpose (A-5): the field is named with the words it shows - found in the palette, which keeps its name
const field = () => within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox");

let asked;
const own = Element.prototype.scrollIntoView;
beforeEach(() => {
  asked = [];
  Element.prototype.scrollIntoView = function scrollIntoView(how) { asked.push({ id: this.id, how }); };
});
afterEach(() => {
  if (own) Element.prototype.scrollIntoView = own;
  else delete Element.prototype.scrollIntoView;
});

async function openPalette() {
  window.history.replaceState(null, "", "/");
  signIn(ANA);
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])),
    [`GET ${D}/employees`]: { body: ["Ana", "Bo", "Cy", "Di", "Ed", "Flo"].map((n, i) => ROW(`e${i}`, `${n} Test`)) },
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  await user.keyboard("{Control>}k{/Control}");
  // Go to: the administrator's seven views and Account (Phase 9c's two among them, S4), then the six people
  await waitFor(() => expect(within(screen.getByRole("listbox")).getAllByRole("option")).toHaveLength(14));
  return user;
}
const active = () => field().getAttribute("aria-activedescendant");
const lastAsked = () => asked[asked.length - 1];

describe("the palette's active option is always in sight (A-3)", () => {
  test("each move of the arrows brings the option it reaches into view - the least scroll", async () => {
    const user = await openPalette();
    for (let i = 0; i < 9; i += 1) {
      await user.keyboard("{ArrowDown}");
      expect(lastAsked()).toEqual({ id: active(), how: { block: "nearest" } });
    }
    expect(screen.getByRole("option", { name: /Bo Test/ }).id).toBe(active());     // the tenth: past the box's foot
  });

  test("Up from the first goes round to the last - brought into view", async () => {
    const user = await openPalette();
    await user.keyboard("{ArrowUp}");
    const options = within(screen.getByRole("listbox")).getAllByRole("option");
    expect(active()).toBe(options[options.length - 1].id);
    expect(lastAsked()).toEqual({ id: active(), how: { block: "nearest" } });
  });

  test("typed: the first match is the active one - in view", async () => {
    const user = await openPalette();
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
    await user.type(field(), "test");
    expect(active()).toBe(screen.getByRole("option", { name: /Ana Test/ }).id);
    expect(lastAsked()).toEqual({ id: active(), how: { block: "nearest" } });
  });
});
