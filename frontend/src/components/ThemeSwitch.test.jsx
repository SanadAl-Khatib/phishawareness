// Phase 8, S5 (N707): one switch "Dark mode" - a button with role="switch" whose visible words are always its name
// (WCAG 2.5.3: a voice user says what they see) and whose aria-checked says whether the dark palette is on. It is
// on the signed-out card and in the group "Your account"; every switch on the page, the page itself and the stored
// choice stay in step.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { THEME_KEY, followTheme, showTheme } from "../theme.js";
import { accountBlock, fakeServer, signIn } from "../test/server.js";
import ThemeSwitch from "./ThemeSwitch.jsx";

const shown = () => document.documentElement.getAttribute("data-theme");
afterEach(() => { document.documentElement.removeAttribute("data-theme"); });

describe("the switch", () => {
  test("its name is its visible words, and it says whether the dark palette is on", () => {
    showTheme();                                             // nothing chosen, no system answer: dark
    render(<ThemeSwitch />);
    const dark = screen.getByRole("switch", { name: "Dark mode" });
    expect(dark).toHaveTextContent(/^Dark mode$/);
    expect(dark).toHaveAttribute("aria-checked", "true");
    expect(dark).toHaveAttribute("type", "button");
  });

  test("pressing it chooses: the page, the switch and the stored choice follow - and back", async () => {
    showTheme();
    const user = userEvent.setup();
    render(<ThemeSwitch />);
    const dark = screen.getByRole("switch", { name: "Dark mode" });
    await user.click(dark);
    expect(dark).toHaveAttribute("aria-checked", "false");
    expect(shown()).toBe("light");
    expect(localStorage.getItem(THEME_KEY)).toBe("light");
    await user.keyboard("{Enter}");                          // the focus stayed on it
    expect(dark).toHaveAttribute("aria-checked", "true");
    expect(shown()).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  });

  test("two switches on the page stay in step", async () => {
    showTheme();
    const user = userEvent.setup();
    render(<><ThemeSwitch /><ThemeSwitch /></>);
    const [one, two] = screen.getAllByRole("switch", { name: "Dark mode" });
    await user.click(one);
    expect(two).toHaveAttribute("aria-checked", "false");
  });

  test("a change of the system's setting while nothing is chosen moves the switch", () => {
    const heard = new Set();
    const query = { media: "(prefers-color-scheme: light)", matches: false,
                    addEventListener: (t, f) => heard.add(f), removeEventListener: (t, f) => heard.delete(f) };
    vi.stubGlobal("matchMedia", () => query);
    const stop = followTheme();
    showTheme();
    render(<ThemeSwitch />);
    expect(screen.getByRole("switch", { name: "Dark mode" })).toHaveAttribute("aria-checked", "true");
    query.matches = true;
    React.act(() => heard.forEach((f) => f({ matches: true })));
    expect(screen.getByRole("switch", { name: "Dark mode" })).toHaveAttribute("aria-checked", "false");
    stop();
  });
});

describe("where it is", () => {
  test("on the signed-out card", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByLabelText("Email");
    expect(screen.getByRole("main")).toContainElement(screen.getByRole("switch", { name: "Dark mode" }));
  });

  test("in the group Your account of a signed-in console", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }])));
    render(<App />);
    await screen.findByRole("banner");
    expect(within(accountBlock()).getByRole("switch", { name: "Dark mode" })).toBeInTheDocument();
    expect(screen.getAllByRole("switch")).toHaveLength(1);
  });
});
