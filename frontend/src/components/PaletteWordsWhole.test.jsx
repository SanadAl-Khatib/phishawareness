// Phase 8, the review's A56b-4 (the accessibility review; WCAG 1.4.10): A56-4 gave the command palette's field a line of
// its own on a phone, and its placeholder - its only visible words, and its name (A-5) - fit there for an
// administrator ("Search pages, people and campaigns", by a few pixels at 320 px). A super administrator with an
// organisation open has four groups: "Search pages, organisations, people and campaigns" (about 301 px - the fifth
// look measured it) needs a window of about 395 px - cut at 320, 360, 375 and 390 px, the common phone widths. Now
// the words are the field's label: read by screen readers only on a wider screen, where the placeholder shows them
// whole; on a phone (480 px wide or less) shown above the field, where they wrap - and the placeholder, cut there, is
// hidden. The name stays the words shown (2.5.3). jsdom has no layout: the sheet's rules are read (as
// PaletteHeadWraps.test.jsx reads them). Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { css, declsOf, media, outside } from "../test/css.js";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = (tid) => `/api/v1/tenants/${tid}/dashboard`;
const reads = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D(tid)}/${p}`, NOT_HERE]));
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const palette = () => screen.getByRole("dialog", { name: "Search the console" });
const field = () => within(palette()).getByRole("combobox");
const PHONE = "(max-width: 480px)";
const phone = (selector) => declsOf(media(PHONE), selector);

// `org`: a super administrator's organisation remembered - opened as the console starts (PalettePlaceholder's way)
async function opened(profile, routes = {}, org = null) {
  window.history.replaceState(null, "", "/");
  if (org) localStorage.setItem("phish_org", org);
  signIn(profile);
  fakeServer({ ...reads("t1"), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  if (org) await waitFor(() => expect(window.location.hash).toBe(`#/overview?org=${org}`));
  const user = userEvent.setup();
  await user.keyboard("{Control>}k{/Control}");
  return user;
}

describe("the palette's words are the field's label, whole on a phone (A56b-4)", () => {
  test.each([
    ["a super administrator, an organisation open", { role: "super_admin", tenant_id: null,
                                                      email: "owner@example.test" },
     { "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } }, "t1",
     "Search pages, organisations, people and campaigns"],
    ["an organisation administrator", { role: "org_admin", tenant_id: "t1", email: "ana@example.test" }, {}, null,
     "Search pages, people and campaigns"],
  ])("%s: a label above the field holds the words - its name, as the placeholder shows them", async (
    _, profile, routes, org, words) => {
    await opened(profile, routes, org);
    await waitFor(() => expect(field()).toHaveAttribute("placeholder", words));
    const [label] = field().labels;
    expect(label).toBeDefined();
    expect(label.textContent).toBe(words);
    expect(label.closest(".palette-head").firstElementChild).toBe(label);      // above the field, in the DOM order
    expect(label).toHaveClass("palette-label");
    expect(field()).toHaveAccessibleName(words);
    expect(field()).not.toHaveAttribute("aria-label");                           // one name, from the label
  });

  test("wider than 480 px the label is for screen readers only: the placeholder shows the words whole", () => {
    const base = declsOf(outside(), ".palette-label");
    expect(base).toMatch(/position:\s*absolute/);
    expect(base).toMatch(/width:\s*1px/);
    expect(base).toMatch(/height:\s*1px/);
    expect(base).toMatch(/clip:\s*rect\(0 0 0 0\)/);
    expect(base).toMatch(/white-space:\s*nowrap/);
  });

  test("480 px or narrower: the label is shown on a line of its own above the field, its words wrapping - and the "
    + "placeholder, cut there, is hidden", () => {
    const label = phone(".palette-label");
    expect(label).toMatch(/position:\s*static/);
    expect(label).toMatch(/width:\s*auto/);
    expect(label).toMatch(/height:\s*auto/);
    expect(label).toMatch(/clip:\s*auto/);
    expect(label).toMatch(/white-space:\s*normal/);
    expect(label).toMatch(/flex-basis:\s*100%/);
    // hidden by its opacity, not its colour: a contrast theme forces colours, never opacity
    expect(phone(".palette-head .palette-field::placeholder")).toMatch(/opacity:\s*0\s*(;|$)/);
  });

  test("... the phone's rule after the label's own, which it changes", () => {
    const depthAt = (at) => [...css.slice(0, at)].reduce((d, c) => d + (c === "{") - (c === "}"), 0);
    const base = css.indexOf(".palette-label {");
    const later = css.indexOf(".palette-label {", base + 1);
    expect(depthAt(base)).toBe(0);                    // the first: the label's own rule, in no @media block
    expect(later).toBeGreaterThan(base);
    expect(depthAt(later)).toBe(1);
    expect(css.slice(css.lastIndexOf("@media", later)).startsWith(`@media ${PHONE} {`)).toBe(true);
  });
});
