// Phase 8, N1562 (chat 55's U-2, its second half; chat 58 item 7): a tab's EARLIER history entries, written while
// another account was signed in on it, still opened for the next account by Back - its pages, its organisation, its
// filters. Now each entry the console writes carries a mark of the account signed in then (in the entry's own state,
// never in the address - a hash of the account, not its address), and a move onto an entry of ANOTHER account keeps
// the view on show and writes the console's own address over that entry, as for an address that is no route (R-10).
// The same account signing in again goes on with its own entries (N1128). A page loaded on such an entry opens none
// of it either. Only fetch is replaced; the history is jsdom's own.
import React from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { accountMark } from "./route.js";
import { accountBlock, fakeServer, inMinutes, sections, signIn, signInSteps, typeCode } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BEN = { ...ANA, email: "ben@example.test" };
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "POST /api/v1/auth/logout": { body: { status: "logged_out" } }, "GET /api/v1/setup/status": { body: { needed: false } } };
const h1 = () => screen.getByRole("heading", { level: 1 });
const back = () => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  window.history.back();
  await moved;
  await new Promise((resolve) => { setTimeout(resolve, 30); });
});
const tab = (name) => within(sections()).getByRole("link", { name });

beforeEach(() => window.history.pushState(null, "", "/"));

// Ana signed in on her Overview, then on People, then Trends - three entries of hers; signed out
async function anasThreeEntries(next) {
  window.history.replaceState(null, "", "/#/overview");
  signIn(ANA);
  fakeServer({ ...READS, ...signInSteps({ ...next, signed_in_until: inMinutes(480) }) });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(tab("People"));
  await user.click(tab("Trends"));
  expect(h1()).toHaveTextContent("Trends");
  await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
  const email = await screen.findByLabelText("Email");
  await user.clear(email);
  await user.type(email, next.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await screen.findByRole("banner");
  return user;
}

describe("Back never opens another account's pages (N1562)", () => {
  test("Ben signs in where Ana was: Back stays on his Overview - each of her entries written over with his address",
    async () => {
      await anasThreeEntries(BEN);
      expect(h1()).toHaveTextContent("Overview");
      for (let i = 0; i < 2; i += 1) {
        await back();
        expect(h1()).toHaveTextContent("Overview");
        expect(window.location.hash).not.toMatch(/people|trends/);
        expect(window.history.state?.who).toBe(accountMark(BEN.email));
      }
      expect(JSON.stringify(window.history.state)).not.toContain("example.test");      // no address in the mark
    });

  test("the same account signing in again goes on with its own entries (N1128)", async () => {
    await anasThreeEntries(ANA);
    await back();
    expect(h1()).toHaveTextContent("People");
  });

  test("the guide says so", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("A page opened while another account was signed in at that tab is never opened again: Back "
      + "or Forward onto it leaves the page on show, and puts its address back.");
  });

  test("a page loaded on another account's entry opens none of it", async () => {
    window.history.replaceState({ at: 2, run: "earlier", who: accountMark(ANA.email) }, "", "/#/people");
    signIn(BEN);
    fakeServer(READS);
    render(<App />);
    await screen.findByRole("banner");
    expect(h1()).toHaveTextContent("Overview");
    expect(window.location.hash).not.toContain("people");
  });
});
