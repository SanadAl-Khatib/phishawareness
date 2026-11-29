// Phase 8, S9: at 760 px or narrower the sidebar is a drawer behind the top bar's "Menu" (aria-expanded,
// aria-controls). Open, it takes the focus (the current section), the content behind it is inert and Tab stays in
// it; Escape, a click outside it, a move to a view and a wider window close it, and the focus goes back to Menu -
// or, after a move, to the view's name (N706). The drawer is always the expanded rail; 320 px never scrolls sideways
// (the organisation picker's own row - the 29 px of GATE2_PHASE7B 12.3).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, sections, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = {
  ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
};
// a phone's window: the drawer's query (and the rail's) match until the test widens it
function phone() {
  const state = { phone: true };
  const heard = new Set();
  vi.stubGlobal("matchMedia", (q) => ({
    media: q,
    get matches() { return /max-width: (760|1080)px/.test(q) && state.phone; },
    addEventListener: (t, f) => heard.add(f), removeEventListener: (t, f) => heard.delete(f),
  }));
  const to = (next) => { state.phone = next; act(() => heard.forEach((f) => f({ matches: next }))); };
  return { widen: () => to(false), narrow: () => to(true) };
}
async function console_() {
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}
const menu = () => screen.getByRole("button", { name: "Menu" });
const drawer = () => screen.getByRole("banner");

describe("the drawer", () => {
  test("Menu: its name, collapsed, controlling the sidebar", async () => {
    phone();
    await console_();
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(menu()).toHaveAttribute("aria-controls", drawer().id);
    expect(drawer().id).toBeTruthy();
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
  });

  test("open: the focus goes to the current section and the content behind is inert", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    expect(menu()).toHaveAttribute("aria-expanded", "true");
    expect(within(sections()).getByRole("button", { name: "Overview" })).toHaveFocus();
    expect(screen.getByRole("main", { hidden: true })).toHaveAttribute("inert");
    expect(drawer()).toHaveClass("open");
  });

  // the round's own first stop, not just any stop inside the drawer (RA16 (f): "inside" passed for any of them)
  test("Tab and Shift+Tab stay in the drawer: from its last stop to its first and back", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    within(accountBlock()).getByRole("button", { name: "Sign out" }).focus();
    await user.tab();
    expect(within(drawer()).getByRole("button", { name: "Close menu" })).toHaveFocus();
    await user.tab({ shift: true });
    expect(within(accountBlock()).getByRole("button", { name: "Sign out" })).toHaveFocus();
  });

  // S9b (the manager's finding): the phone rule hides the fold button (`.rail-toggle { display: none }` at 760 px) -
  // a stop that is not drawn must not be the first or the last of the round (jsdom draws nothing: the test hides it
  // as the rule does)
  test("the round goes over the stops that are drawn: the fold button the phone rule hides is none of them", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    screen.getByRole("button", { name: /^(Collapse|Expand) sidebar$/ }).style.display = "none";
    // the round's first stop is the drawer's own "Close menu" now (FR1, RA3) - it was the first section
    const first = within(drawer()).getByRole("button", { name: "Close menu" });
    const last = within(accountBlock()).getByRole("button", { name: "Sign out" });
    last.focus();
    await user.tab();
    expect(first).toHaveFocus();
    await user.tab({ shift: true });
    expect(last).toHaveFocus();
  });

  test("a stop inside something hidden is not drawn either", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    screen.getByRole("button", { name: /^(Collapse|Expand) sidebar$/ }).style.display = "none";
    accountBlock().style.display = "none";                       // its three controls with it
    // the round's first stop is the drawer's own "Close menu" now (FR1, RA3) - it was the first section
    const first = within(drawer()).getByRole("button", { name: "Close menu" });
    const last = within(sections()).getByRole("button", { name: "To review" });
    last.focus();
    await user.tab();
    expect(first).toHaveFocus();
  });

  test("Escape closes it: the focus goes back to Menu and the content is reachable again", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    await user.keyboard("{Escape}");
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(menu()).toHaveFocus();
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
    expect(drawer()).not.toHaveClass("open");
  });

  test("a move to a view closes it and the focus goes to the view's name", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    const bounced = vi.spyOn(menu(), "focus");     // never via Menu: a screen reader would say it first
    await user.click(within(sections()).getByRole("button", { name: "People" }));
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("heading", { level: 1, name: "People" })).toHaveFocus();
    expect(bounced).not.toHaveBeenCalled();
  });

  test("a click outside it closes it", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    await user.click(document.querySelector(".scrim"));
    expect(menu()).toHaveAttribute("aria-expanded", "false");
  });

  test("a window that grows past 760 px closes it", async () => {
    const window_ = phone();
    const user = await console_();
    await user.click(menu());
    window_.widen();
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
    window_.narrow();                                  // and it does not open again by itself
    expect(menu()).toHaveAttribute("aria-expanded", "false");
  });

  test("on a wide window Menu opens nothing that makes the content inert", async () => {
    const user = await console_();                     // no matchMedia answer: a wide window
    await user.click(menu());
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
  });
});

// FR1 (RA3): a touch screen reader has no Escape, the scrim is hidden and Menu is inert - a named way out, first in
// the drawer; and the drawer opens on the current section - Account too (it opened on Overview there)
describe("Close menu", () => {
  test("first in the drawer, 44 px: it closes the drawer and the focus goes back to Menu", async () => {
    phone();
    const user = await console_();
    await user.click(menu());
    const close = within(drawer()).getByRole("button", { name: "Close menu" });
    const stops = [...drawer().querySelectorAll("button, a[href], input, select, textarea")];
    expect(stops[0]).toBe(close);
    await user.click(close);
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(menu()).toHaveFocus();
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
    expect(readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8"))
      .toMatch(/\.drawer-close \{[^}]*min-height:\s*44px/);
  });

  test("drawn only while the sidebar is the drawer", async () => {
    await console_();
    expect(screen.queryByRole("button", { name: "Close menu" })).toBeNull();
  });

  test("on the Account view the drawer opens on Account, the current section", async () => {
    phone();
    const user = await console_();
    fakeServer({ ...READS, "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } } });
    await user.click(within(accountBlock()).getByRole("button", { name: "Account" }));
    await user.click(menu());
    expect(within(accountBlock()).getByRole("button", { name: "Account" })).toHaveFocus();
  });
});

describe("its styles at 760 px or narrower (read from styles.css)", () => {
  const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");     // run from frontend/
  const phoneBlock = () => {
    const m = [...css.matchAll(/@media \(max-width: 760px\) \{([\s\S]*?)\n\}/g)].map((x) => x[1]).join("\n");
    expect(m).not.toBe("");
    return m;
  };
  const rulesIn = (block, selector) => [...block.matchAll(/(^|\n)\s*([^{}\n/][^{}]*)\{([^}]*)\}/g)]
    .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");

  test("Menu shows only there", () => {
    expect([...css.matchAll(/(^|\n)\.menu-btn\s*\{([^}]*)\}/g)].map((m) => m[2]).join("\n")).toMatch(/display:\s*none/);
    expect(rulesIn(phoneBlock(), ".menu-btn")).toMatch(/display:\s*inline-grid/);
    // ... and in that order (FR1, RR10): the phone's rule comes after every base rule that hides Menu - the same
    // specificity, so the later wins; a base rule moved after it would hide Menu on every phone, unseen in jsdom
    const shownAt = css.search(/\.menu-btn\s*\{\s*display:\s*inline-grid/);
    const hiddenAt = [...css.matchAll(/(^|\n)\.menu-btn\s*\{[^}]*display:\s*none/g)].map((m) => m.index);
    expect(hiddenAt.length).toBeGreaterThan(0);
    for (const at of hiddenAt) expect(at).toBeLessThan(shownAt);
  });

  test("a closed drawer is out of sight and out of the Tab order; an open one is in sight", () => {
    expect(rulesIn(phoneBlock(), ".sidebar")).toMatch(/visibility:\s*hidden/);
    expect(rulesIn(phoneBlock(), ".sidebar.open")).toMatch(/visibility:\s*visible/);
  });

  test("the drawer is always the expanded rail: a folded choice's clipped words are shown again", () => {
    // the fold's rules reach only the sidebar (FR1, RC1 - changed on purpose: the selector is the scoped one)
    expect(rulesIn(phoneBlock(), ".shell.nav-folded .sidebar .label")).toMatch(/position:\s*static/);
    expect(rulesIn(phoneBlock(), ".shell.nav-folded .sidebar .label")).toMatch(/clip:\s*auto/);
  });

  test("44 px targets in the drawer", () => {
    // the sections' tabs: the sidebar's own (RC1 - changed on purpose: was every `.tab`)
    for (const sel of [".sidebar .tab", ".menu-btn"]) {
      expect(rulesIn(phoneBlock(), sel), sel).toMatch(/(min-)?height:\s*44px/);
    }
  });

  test("320 px: the organisation picker takes its own row and may shrink (12.3's 29 px)", () => {
    expect(rulesIn(phoneBlock(), ".org-pick .select")).toMatch(/min-width:\s*0/);
    expect(rulesIn(phoneBlock(), ".org-pick")).toMatch(/flex:\s*1 1 100%/);
  });
});
