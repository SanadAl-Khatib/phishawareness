// Phase 8, S8: the console's sidebar folds to a 76 px rail. One button, outside the navigation, whose name says what
// it will do - "Collapse sidebar" while the sidebar is open, "Expand sidebar" while it is folded - the same words as
// its tooltip, and no aria-pressed (the manager's N719, which replaces N708's constant name). The choice is
// kept as `phish_nav_collapsed` = "1" (folded) | "0"; another stored value counts as none and is removed. With no
// choice, 1080 px or narrower starts folded and follows the width; a choice wins over the width. Folded, the labels
// are clipped for the eye but never removed: every control keeps its name.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, sections, signIn } from "./test/server.js";

const KEY = "phish_nav_collapsed";
const READS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
// the window's width as matchMedia answers it: only the rail's own query is ever narrow here
function width(narrow) {
  const state = { narrow };
  const heard = new Set();
  const query = { media: "(max-width: 1080px)", get matches() { return state.narrow; },
                  addEventListener: (t, f) => heard.add(f), removeEventListener: (t, f) => heard.delete(f) };
  vi.stubGlobal("matchMedia", (q) => (q === query.media ? query
    : { media: q, matches: false, addEventListener() {}, removeEventListener() {} }));
  return { change(next) { state.narrow = next; act(() => heard.forEach((f) => f({ matches: next, media: query.media }))); } };
}
async function console_() {
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}
const fold = () => screen.getByRole("button", { name: /^(Collapse|Expand) sidebar$/ });
const folded = () => document.querySelector(".shell").classList.contains("nav-folded");

describe("the fold button", () => {
  test("open: its name and tooltip say \"Collapse sidebar\", no pressed state, outside the navigation", async () => {
    width(false);
    await console_();
    expect(fold()).toHaveAccessibleName("Collapse sidebar");
    expect(fold()).toHaveAttribute("title", "Collapse sidebar");
    expect(fold()).not.toHaveAttribute("aria-pressed");
    expect(fold()).toHaveAttribute("type", "button");
    expect(fold()).not.toHaveAttribute("aria-expanded");
    expect(sections()).not.toContainElement(fold());
    expect(folded()).toBe(false);
  });

  test("pressing it folds and keeps the choice - its name then says \"Expand sidebar\"; pressing again opens", async () => {
    width(false);
    const user = await console_();
    await user.click(fold());
    expect(fold()).toHaveAccessibleName("Expand sidebar");
    expect(fold()).toHaveAttribute("title", "Expand sidebar");
    expect(fold()).toHaveFocus();
    expect(folded()).toBe(true);
    expect(localStorage.getItem(KEY)).toBe("1");
    await user.keyboard("{Enter}");
    expect(fold()).toHaveAccessibleName("Collapse sidebar");
    expect(folded()).toBe(false);
    expect(localStorage.getItem(KEY)).toBe("0");
  });

  test("with no choice, 1080 px or narrower starts folded and follows the width", async () => {
    const window_ = width(true);
    await console_();
    expect(folded()).toBe(true);
    window_.change(false);
    expect(folded()).toBe(false);
    window_.change(true);
    expect(folded()).toBe(true);
  });

  test("a choice wins over the width, now and later", async () => {
    localStorage.setItem(KEY, "0");
    const window_ = width(true);
    await console_();
    expect(folded()).toBe(false);
    window_.change(false);
    window_.change(true);
    expect(folded()).toBe(false);
  });

  test("a stored value of another shape counts as none and is removed", async () => {
    localStorage.setItem(KEY, "yes");
    width(true);
    await console_();
    expect(folded()).toBe(true);                 // the width's
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  test("storage that throws: it still folds, for this page", async () => {
    width(false);
    const user = await console_();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("storage off"); });
    await user.click(fold());
    expect(folded()).toBe(true);
  });

  test("folded, every control of the rail keeps its name", async () => {
    width(true);
    await console_();
    expect(folded()).toBe(true);
    expect(within(sections()).getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Overview", "People", "Trends", "Manage", "To review"]);
    expect(within(accountBlock()).getByRole("button", { name: "Account" })).toBeInTheDocument();
    expect(within(accountBlock()).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(within(accountBlock()).getByRole("switch", { name: "Dark mode" })).toBeInTheDocument();
    expect(within(accountBlock()).getByText("ana@example.test")).toBeInTheDocument();
    // each control's words sit in the part the folded rail clips (.label / .switch-label), so the eye sees the icon
    const words = [...within(sections()).getAllByRole("button"),
      within(accountBlock()).getByRole("button", { name: "Account" }),
      within(accountBlock()).getByRole("button", { name: "Sign out" })];
    for (const b of words) expect(b.querySelector(".label")).toHaveTextContent(b.textContent);
    expect(within(accountBlock()).getByRole("switch").querySelector(".switch-label")).toHaveTextContent("Dark mode");
  });
});

describe("the folded rail's styles (read from styles.css)", () => {
  const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");     // run from frontend/
  const folding = [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)].filter((m) => m[2].includes(".nav-folded"));

  test("it is 76 px wide", () => {
    expect(folding.some((m) => /grid-template-columns:\s*76px/.test(m[3]))).toBe(true);
  });

  test("no label is removed - nothing inside the folded rail is display: none or visibility: hidden", () => {
    expect(folding.length).toBeGreaterThan(0);
    for (const m of folding) expect(m[3], m[2]).not.toMatch(/display:\s*none|visibility:\s*hidden/);
  });

  test("the labels, the product's name and the person's details are clipped for the eye", () => {
    const clip = folding.find((m) => /clip:\s*rect\(0 0 0 0\)/.test(m[3]));
    expect(clip).toBeTruthy();
    for (const part of [".label", ".brand-copy", ".who", ".switch-label"]) expect(clip[2]).toContain(part);
  });
});

// FB1 (the browser look's question a): folded, the rail shows icons only - a mouse user is told each one's words by
// a tooltip, the button's own name; open, the words are seen and no tooltip repeats them
describe("the folded rail's buttons say their words to a mouse", () => {
  const railButtons = () => [...within(sections()).getAllByRole("button"),
    ...within(accountBlock()).getAllByRole("button"), within(accountBlock()).getByRole("switch")];
  test("folded: each button's tooltip is its name; open: none", async () => {
    width(false);
    const user = await console_();
    for (const button of railButtons()) expect(button, button.textContent).not.toHaveAttribute("title");
    await user.click(fold());
    expect(folded()).toBe(true);
    const tips = railButtons().map((button) => [button.getAttribute("title"), button.textContent.trim()]);
    expect(tips.length).toBeGreaterThanOrEqual(7);
    for (const [tip, words] of tips) expect(tip).toBe(words);
  });
});
