// Phase 8's fix round, A-1 (the accessibility review of chat 53, WCAG 2.4.11): Campaign alerts closes as soon as the
// focus is anywhere outside it - Tab past its last entry, Shift+Tab back past its button, a focus moved elsewhere -
// with no move of the focus (the person moved it); inside it, it stays open. And it never covers a control of the bar:
// at 760 px or less it hangs across the width from the foot of the actions' row (the row holds it), under every
// control there - the bell first - where it covered them from a fixed 72 px. Only fetch is replaced; jsdom draws
// nothing, so the place is read from the stylesheet.
// F59b-5 (Phase 8, chat 59's third fix round): the cover a page gets as it is left (G1, away.js) is not outside it - the
// cover's heading taking the focus closes nothing, and the entry that had the focus takes it back when the cover goes.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { installAway, isCovered } from "../away.js";
import { declsOf, media, outside } from "../test/css.js";
import { fakeServer, signIn } from "../test/server.js";

installAway();
// the page left, and given back from the browser's cache
const page = (type) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: true });
  return e;
};

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const CAMP = (id, name, submitted) => ({ campaign_id: id, name, vector: "credential_harvest", tier: 2, targets: 10,
  mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen: 0, department: null });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });

async function openAlerts() {
  window.history.replaceState(null, "", "/#/trends");
  signIn(ANA);
  fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])),
    [`GET ${D}/campaigns`]: { body: [CAMP("c1", "Invoice lure", 2), CAMP("c3", "Payroll update", 4)] },
    [`POST ${D}/campaigns/seen`]: { body: { status: "seen" } } });       // opening marks what it shows (N1404)
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
  await user.click(bell());
  await within(region()).findByRole("button", { name: /Payroll update/ });
  return user;
}

describe("Campaign alerts closes when the focus leaves it; it never covers a control (A-1)", () => {
  test("Tab past its last entry: it closes, the focus where Tab put it", async () => {
    const user = await openAlerts();
    await user.tab();
    await user.tab();
    expect(within(region()).getByRole("button", { name: /Payroll update/ })).toHaveFocus();
    await user.tab();
    expect(region()).toBeNull();
    expect(screen.getByRole("button", { name: "Export" })).toHaveFocus();
    expect(bell()).toHaveAttribute("aria-expanded", "false");
  });

  test("Shift+Tab back past its button: it closes", async () => {
    const user = await openAlerts();
    expect(bell()).toHaveFocus();
    await user.tab({ shift: true });
    expect(region()).toBeNull();
    expect(screen.getByRole("button", { name: "Search" })).toHaveFocus();
  });

  test("the focus moved elsewhere by a script or a click: it closes", async () => {
    await openAlerts();
    await act(async () => { screen.getByRole("heading", { level: 1 }).focus(); });
    expect(region()).toBeNull();
  });

  test("inside it - its entries and its button - it stays open", async () => {
    const user = await openAlerts();
    await user.tab();
    await user.tab({ shift: true });
    expect(bell()).toHaveFocus();
    expect(region()).not.toBeNull();
  });

  test("F59b-5: the cover taking the focus as the page is left is not outside it - it stays open under the cover, "
    + "and its entry, which had the focus, takes it back when the cover goes", async () => {
    const user = await openAlerts();
    await user.tab();
    await user.tab();
    const entry = within(region()).getByRole("button", { name: /Payroll update/ });
    expect(entry).toHaveFocus();
    await act(async () => { window.dispatchEvent(page("pagehide")); });
    expect(document.querySelector(".away-cover h1")).toHaveFocus();       // the cover has it (N2416) ...
    expect(region()).not.toBeNull();                                     // ... the alerts stay open under it
    await act(async () => { window.dispatchEvent(page("pageshow")); });   // back: asked at once, its 200 uncovers
    await waitFor(() => expect(isCovered()).toBe(false));
    expect(entry).toHaveFocus();
    expect(region()).not.toBeNull();
  });

  test("at 760 px or less it hangs from the foot of the actions' row, across it - never fixed over the bar", () => {
    // everywhere: under its containing block's foot
    const base = declsOf(outside(), ".alerts-pop");
    expect(base).toMatch(/position:\s*absolute/);
    expect(base).toMatch(/top:\s*calc\(100% \+ 6px\)/);
    // at 760 px or less that block is the actions' row - not the bell's own box - and the region spans it
    const phone = media("(max-width: 760px)");
    expect(declsOf(phone, ".topbar .actions")).toMatch(/position:\s*relative/);
    expect(declsOf(phone, ".alerts")).toMatch(/position:\s*static/);
    const pop = declsOf(phone, ".alerts-pop");
    expect(pop).toMatch(/left:\s*0;/);
    expect(pop).toMatch(/right:\s*0;/);
    expect(pop).toMatch(/width:\s*auto/);
    expect(pop).not.toMatch(/position|top/);
  });
});
