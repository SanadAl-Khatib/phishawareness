// Phase 8, F7 (his 1.7): the console printed. Ours had no print sheet: `@media print` now prints in the LIGHT palette's
// values whatever the screen shows (his newer copy hard-codes warm sand - ours takes the palette itself, and this test
// keeps the two the same), hides what is not the page's content - the sidebar, the top bar, the drawer and every scrim,
// the toasts, the palette, Campaign alerts, the skip link - and lets the content take the page. A line at the top of the
// printed page says what it is: the product, the view, the organisation, the date - hidden from a screen reader and no
// heading (the page's own h1 is the heading). No Print button. (jsdom has no print media: the rules are read.)
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { css, declsOf, media, outside } from "./test/css.js";
import { fakeServer, signIn } from "./test/server.js";

const print = media("print");
const vars = (decls) => Object.fromEntries([...decls.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, k, v]) => [k, v.trim()]));
const light = vars(declsOf(outside(), '[data-theme="light"]'));
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };

describe("the console printed (F7)", () => {
  test("in the light palette's values, whatever the screen shows - each one, the same", () => {
    expect(Object.keys(light).length).toBeGreaterThan(40);
    const printed = { ...vars(declsOf(print, ":root")), ...vars(declsOf(print, "[data-theme]")) };
    expect(printed).toEqual(light);
    expect(declsOf(print, "[data-theme]")).toMatch(/color-scheme:\s*light/);
    expect(declsOf(print, ":root")).toBe(declsOf(print, "[data-theme]"));      // one rule for both
  });

  test("what is not the page's content is not printed", () => {
    for (const selector of [".sidebar", ".topbar", ".scrim", ".drawer-scrim", ".modal-scrim", ".toasts",
      ".alerts", ".skip-link"]) {
      expect(declsOf(print, selector), selector).toMatch(/display:\s*none\s*!important/);
    }
  });

  test("the content takes the page", () => {
    expect(declsOf(print, ".shell")).toMatch(/display:\s*block/);
    expect(declsOf(print, ".main")).toMatch(/padding:\s*0/);
  });

  test("the line at the top: shown in print only", () => {
    expect(declsOf(outside(), ".print-head")).toMatch(/display:\s*none/);
    expect(declsOf(print, ".print-head")).toMatch(/display:\s*block/);
  });

  test("it says what is printed - the product, the view, the date - hidden from a screen reader, no heading",
    async () => {
      signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
      fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
        (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])));
      render(<App />);
      await screen.findByRole("banner");
      const head = document.querySelector(".print-head");
      expect(head).toHaveAttribute("aria-hidden", "true");
      expect(head.tagName).not.toMatch(/^H\d$/);
      expect(head.querySelector("h1, h2, h3, [role='heading']")).toBeNull();
      expect(head.textContent).toMatch(/^Phishing Risk Console - Overview - \w{3} \d{1,2}, \d{4}$/);
      expect(head.closest("main")).not.toBeNull();
    });

  test("a super administrator's names the organisation too", async () => {
    localStorage.setItem("phish_org", "t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
      "GET /api/v1/organisations": { body: [{ id: "t1", name: "Contoso", created_at: null, users: 1, invited: 0,
                                             employees: 3 }] } });
    render(<App />);
    await screen.findByText("Showing Contoso");
    expect(document.querySelector(".print-head").textContent).toMatch(/^Phishing Risk Console - Overview - Contoso - /);
  });

  test("no Print button", () => {
    expect(css).not.toMatch(/print-btn/);
  });
});
