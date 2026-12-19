// Phase 8, S6 (N702, N705): the console's icons are drawn by us as inline SVG from one fixed map, hidden from screen
// readers (the words beside each one name the control); the product mark is N702's drawing, and the page's icon the
// same drawing in white on the brand colour; no text glyph is part of a control's name any more.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { ICONS, Icon, Mark } from "./components/icons.jsx";
import { fakeServer, signIn } from "./test/server.js";

const FRONTEND = process.cwd();                                   // run from frontend/
const MARK_PATHS = ["M12 3 21.5 20h-19Z", "M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1"];
const dashboard = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

describe("the drawings", () => {
  test("the map holds what the shell draws", () => {
    expect(Object.keys(ICONS).sort()).toEqual(["account", "aiprovider", "alert", "bell", "calculation", "check",
      "chevron", "close", "export", "manage", "menu", "organisations", "overview", "people", "recompute", "review",
      "search", "signout", "simulations", "trends"]);     // +2 in S12; +1 (bell) in F9; +3 in Phase 9c (S4)
  });

  test.each(Object.keys(ICONS))("%s: inline lines, hidden from screen readers and from the Tab order", (name) => {
    const { container } = render(<Icon name={name} />);
    const svg = container.querySelector("svg");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("focusable", "false");
    expect(svg).toHaveAttribute("viewBox", "0 0 24 24");
    expect(svg).toHaveAttribute("stroke", "currentColor");
    expect(svg.querySelector("text, image, use, a, foreignObject")).toBeNull();    // no words, nothing fetched
    expect(svg.querySelectorAll("path, circle, rect").length).toBeGreaterThan(0);
  });

  test("a name not in the map draws nothing", () => {
    const { container } = render(<Icon name="no-such-icon" />);
    expect(container).toBeEmptyDOMElement();
  });

  test("the mark is N702's drawing in the text colour, hidden from screen readers", () => {
    const { container } = render(<Mark />);
    const svg = container.querySelector("svg");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("focusable", "false");
    expect(svg).toHaveAttribute("stroke", "currentColor");
    expect([...svg.querySelectorAll("path")].map((p) => p.getAttribute("d"))).toEqual(MARK_PATHS);
    expect(svg.querySelector("circle")).toHaveAttribute("r", "0.9");
  });
});

describe("where they are", () => {
  test("the header: the mark beside the product's name; Export and Recompute named by their words alone", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer(dashboard);
    render(<App />);
    const header = await screen.findByRole("banner");
    expect(within(header).getByText("Phishing Risk Console").closest(".brandmark").querySelector("svg"))
      .toHaveAttribute("aria-hidden", "true");
    expect(within(screen.getByRole("main")).getByRole("button", { name: "Export" })).toBeInTheDocument();
    expect(within(screen.getByRole("main")).getByRole("button", { name: "Recompute" })).toBeInTheDocument();
  });

  test("the signed-out card: the mark beside the product's name", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByLabelText("Email");
    expect(within(screen.getByRole("main")).getByText("Phishing Risk Console").closest(".brandmark")
      .querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  test("no source file draws a text glyph into a control any more", () => {
    const files = [];
    const walk = (dir) => readdirSync(dir, { withFileTypes: true }).forEach((e) => {
      const p = join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else if (/\.jsx?$/.test(e.name) && !/\.test\./.test(e.name)) files.push(p);
    });
    walk(join(FRONTEND, "src"));
    const found = files.filter((f) => /[◇⬇↻]/.test(readFileSync(f, "utf-8")));
    expect(found).toEqual([]);
  });

  test("the page's icon is the mark, white on the brand colour - no picture file", () => {
    const html = readFileSync(join(FRONTEND, "index.html"), "utf-8");
    expect(html).toMatch(/<link rel="icon" href="\/favicon\.svg" type="image\/svg\+xml" \/>/);
    const icon = readFileSync(join(FRONTEND, "public", "favicon.svg"), "utf-8");
    for (const d of MARK_PATHS) expect(icon).toContain(`d="${d}"`);
    expect(icon).toMatch(/<rect [^>]*rx="\d+"[^>]*fill="#0a5f67"/);
    expect(icon).toMatch(/stroke="#ffffff"/);
    expect(existsSync(join(FRONTEND, "public"))
      && readdirSync(join(FRONTEND, "public")).filter((f) => /\.(png|ico|jpe?g|gif|webp)$/i.test(f))).toEqual([]);
  });
});
