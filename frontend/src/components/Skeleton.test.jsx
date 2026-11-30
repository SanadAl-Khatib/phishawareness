// Phase 8, F6 (his 1.6): People, the Overview and Trends, while read, are drawn as their shape - quiet bars where the
// rows, the tiles or the chart will be - and SAID in their old words ("Loading people...", "Loading overview...",
// "Computing trend..."): one shared piece, the bars hidden from a screen reader. People: seven rows. His Overview's had
// no status role (B14): ours has. Trends says it in its own status region (there from the start, X6) - no second region
// inside it. An error replaces it; a read again shows it again.
// F6b (the manager's finding on fef33c0): a live region put in already holding its words is not said (chat 50's look:
// BD50-1; J2) - the words go into the region a moment after it is on the page (App's Announce, N906), and nothing
// around them is marked busy: a busy region - or one inside a busy frame - holds its news back.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { media, outside, rulesFor } from "../test/css.js";
import { deferred, fakeServer, signIn } from "../test/server.js";
import Overview from "./Overview.jsx";
import People from "./People.jsx";
import Trends from "./Trends.jsx";

const D = "/api/v1/tenants/t1/dashboard";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const NEVER = () => new Promise(() => {});
const regionOf = (words) => screen.getAllByRole("status").find((r) => r.textContent === words);
const frame = () => document.querySelector(".skeleton-wrap");
const points = (n) => Array.from({ length: n }, (_, i) => ({
  date: `2026-01-${String(i + 1).padStart(2, "0")}`, mean_hrs: 50 - i * 0.5, high_or_critical: 3, n: 40 }));

function at(hash, routes) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NEVER])), ...routes });
  render(<App />);
  return screen.findByRole("banner");
}

describe("a view being read is drawn as its shape, and said (F6)", () => {
  test("People: a status region, put in empty, then saying \"Loading people...\"; seven rows drawn and not read",
    async () => {
      fakeServer({ [`GET ${D}/employees`]: NEVER });
      render(<main><People tenantId="t1" refreshKey={0} onSelect={() => {}} /></main>);
      const region = frame().querySelector("[role='status']");
      expect(region).toBeEmptyDOMElement();                              // on the page first ...
      await waitFor(() => expect(regionOf("Loading people...")).toBe(region));   // ... then its words: said
      expect(frame().querySelector("[aria-busy]")).toBeNull();
      expect(frame()).not.toHaveAttribute("aria-busy");
      const drawn = frame().querySelector(".skeleton");
      expect(drawn).toHaveAttribute("aria-hidden", "true");
      expect(drawn.querySelectorAll(".skeleton-bar:not(.head)")).toHaveLength(7);
      expect(document.querySelector(".spinner")).toBeNull();
    });

  test("the Overview: a status region too (his had none - B14), said the same way; its tiles drawn", async () => {
    fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend"].map((p) => [`GET ${D}/${p}`, NEVER])));
    render(<main><Overview tenantId="t1" refreshKey={0} /></main>);
    const region = frame().querySelector("[role='status']");
    expect(region).toBeEmptyDOMElement();
    await waitFor(() => expect(regionOf("Loading overview...")).toBe(region));
    expect(frame().querySelector("[aria-busy]")).toBeNull();
    expect(frame().querySelectorAll(".skeleton-tile")).toHaveLength(4);
    expect(frame().querySelector(".skeleton")).toHaveAttribute("aria-hidden", "true");
  });

  test("Trends: said in its own status region - no second region inside it - the chart drawn", async () => {
    fakeServer({ [`GET ${D}/trend`]: NEVER });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    const region = screen.getByRole("status");
    expect(region).toHaveTextContent(/^Computing trend\.\.\.$/);
    expect(within(region).queryAllByRole("status")).toEqual([]);
    expect(region.querySelector("[aria-live], [aria-busy]")).toBeNull();
    expect(region.querySelector(".skeleton-chart")).toHaveAttribute("aria-hidden", "true");
  });

  test("an error replaces it", async () => {
    await at("#/people", { [`GET ${D}/employees`]: NOT_HERE });
    expect(await screen.findByText(/^Couldn't load people:/)).toBeInTheDocument();
    expect(document.querySelector(".skeleton")).toBeNull();
  });

  test("a read again shows it again - Trends' other range", async () => {
    const second = deferred();
    fakeServer({ [`GET ${D}/trend`]: [{ body: { points: points(8) } }, () => second.promise] });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    const user = userEvent.setup();
    await screen.findByText("Showing 8 weeks.");
    expect(document.querySelector(".skeleton")).toBeNull();
    await user.click(screen.getByRole("button", { name: "12 weeks" }));
    expect(screen.getByRole("status")).toHaveTextContent(/^Computing trend\.\.\.$/);
    expect(document.querySelector(".skeleton-chart")).not.toBeNull();
    second.resolve({ body: { points: points(12) } });
    await screen.findByText("Showing 12 weeks.");
    expect(document.querySelector(".skeleton")).toBeNull();
  });

  test("their look: quiet bars in the palette's own tint; a slow pulse only for those who allow motion", () => {
    expect(rulesFor(".skeleton-bar")).toMatch(/background:\s*var\(--ink-700\)/);
    expect(rulesFor(".skeleton-tile")).toMatch(/background:\s*var\(--ink-700\)/);
    expect(rulesFor(".skeleton-block")).toMatch(/background:\s*var\(--ink-700\)/);
    expect(media("(prefers-reduced-motion: no-preference)")).toMatch(/\.skeleton \{[^}]*animation:/);
    expect(outside()).not.toMatch(/\.skeleton \{[^}]*animation:/);       // still, for everyone else
  });
});
