// Phase 8, the fourth browser look's B4-4. On a touch screen (a coarse pointer) People's row boxes were 13 x 13 px and
// its columns' sort buttons 15 px tall - each passed WCAG 2.5.8 only by the room around it: small for a finger all the
// same. On a coarse pointer the boxes are 24 x 24 (2.5.8's size, without the spacing exception) and the sort buttons
// 44 px tall, as the console's other touch targets (the drawer's, the palette's Close); with a mouse nothing changes.
// The rules reach People's own controls: the boxes in the column of picks, the sort buttons in the headers. jsdom draws
// no layout: the stylesheet's rules are read (src/test/css.js), and the page's markup.
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { declsOf, media, rulesFor } from "../test/css.js";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = (id, name) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 });
const BOX = '.table .pick input[type="checkbox"]';
const SORT = ".table th .th-btn";

describe("People's boxes and sort buttons on a touch screen (B4-4)", () => {
  test("on a coarse pointer: the boxes 24 x 24 px, the sort buttons 44 px tall", () => {
    const touch = media("(pointer: coarse)");
    expect(declsOf(touch, BOX)).toMatch(/(^|[^-])width:\s*24px/);
    expect(declsOf(touch, BOX)).toMatch(/(^|[^-])height:\s*24px/);
    expect(declsOf(touch, SORT)).toMatch(/min-height:\s*44px/);
  });

  test("with a mouse nothing changes: those sizes are only in a coarse pointer's rules", () => {
    const touch = media("(pointer: coarse)");
    const elsewhere = (selector) => rulesFor(selector).replace(declsOf(touch, selector), "");
    expect(elsewhere(SORT)).not.toMatch(/min-height/);
    expect(elsewhere(BOX)).not.toMatch(/(^|[^-])(width|height):/);
  });

  test("the rules reach People's own controls: every box, the column's and each row's, and every sort button",
    async () => {
      window.history.replaceState(null, "", "/#/people");
      signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
      fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
        (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: [ROW("e1", "Ana Lima"),
                                                                            ROW("e2", "Bo Chen")] } });
      render(<App />);
      await screen.findByRole("heading", { level: 2, name: /^All people/ });
      const boxes = screen.getAllByRole("checkbox");
      expect(boxes).toHaveLength(3);
      for (const box of boxes) expect(box.matches(BOX)).toBe(true);
      const sorts = screen.getAllByRole("columnheader").map((th) => th.querySelector("button")).filter(Boolean);
      expect(sorts.length).toBeGreaterThan(3);
      for (const button of sorts) expect(button.matches(SORT)).toBe(true);
    });
});
