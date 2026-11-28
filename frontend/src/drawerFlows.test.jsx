// Phase 8, FR1 (the React review): the phone drawer and the focus moves across a sign-out and a press on the view
// already open.
// RR1: a sign-out closes the drawer - the next sign-in in that tab starts with it closed and the page live.
// RR2: a press on the view already open puts the focus on its name at once and leaves no focus move waiting for a
// later, unrelated render.
import React from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, sections, signIn, signInSteps } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE]));
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const phone = () => vi.stubGlobal("matchMedia", (q) => ({ media: q, matches: /max-width: (760|1080)px/.test(q),
  addEventListener() {}, removeEventListener() {} }));
const menu = () => screen.getByRole("button", { name: "Menu" });

describe("RR1: a sign-out closes the phone drawer", () => {
  test("the next sign-in in this tab starts with the drawer closed and the page live", async () => {
    phone();
    signIn(ANA);
    fakeServer({ ...READS, "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
                 "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(ANA) });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(menu());
    expect(menu()).toHaveAttribute("aria-expanded", "true");
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await user.type(await screen.findByLabelText("Email"), "ana@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.type(await screen.findByLabelText("Code from your authenticator app"), "123456");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByRole("banner");
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
  });
});

describe("RR2: a press on the view already open", () => {
  test("puts the focus on its name at once - and leaves nothing to move it later", async () => {
    signIn(ANA);
    fakeServer({ ...READS, "POST /api/v1/tenants/t1/recompute": { body: { scored: 0 } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("button", { name: "Overview" }));
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toHaveFocus();
    // a later render for another reason (a recompute) moves nothing: the focus stays where the person put it
    const recompute = screen.getByRole("button", { name: /Recompute/ });
    await user.click(recompute);
    expect(recompute).toHaveFocus();
  });
});

// RR4: the code question can open over the open drawer (a read paused while the menu is open). If the window then
// widens, the drawer closes - and the page behind the question must stay out of reach until it is answered.
describe("RR4: the code question over the open drawer", () => {
  test("the window widens: the page behind the question stays inert", async () => {
    const state = { phone: true };
    const heard = new Set();
    vi.stubGlobal("matchMedia", (q) => ({ media: q, get matches() { return /max-width: (760|1080)px/.test(q) && state.phone; },
      addEventListener: (t, f) => heard.add(f), removeEventListener: (t, f) => heard.delete(f) }));
    signIn(ANA);
    fakeServer(READS);
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(menu());
    act(() => { window.dispatchEvent(new CustomEvent("phish-confirm-again", { detail: { id: 1, sentence: "" } })); });
    await screen.findByRole("dialog");
    state.phone = false;
    act(() => heard.forEach((f) => f({ matches: false })));
    expect(document.querySelector("main")).toHaveAttribute("inert");
    expect(document.querySelector(".skip-link")).toHaveAttribute("inert");
  });
});

// FR1 (the security review's RS2, the console's half): while the phone drawer is open the page is inert, and a live
// region inside it is never announced. The network's security notice is said from a region outside what goes inert.
describe("RS2: the outside-country notice while the drawer is open", () => {
  test("it is said from a region that is never inert - and seen in the page", async () => {
    phone();
    signIn(ANA);
    fakeServer(READS);
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(menu());
    const SAID = "This network is outside the countries your organisation trusts.";
    act(() => { window.dispatchEvent(new CustomEvent("phish-outside-country", { detail: { sentence: SAID } })); });
    const regions = screen.getAllByRole("alert", { hidden: true }).filter((r) => r.textContent === SAID);
    expect(regions).toHaveLength(1);
    expect(regions[0].closest("[inert]")).toBeNull();
    expect(regions[0].closest("main")).toBeNull();
    expect(document.querySelector("main").textContent).toContain(SAID);       // the banner is still in the page
  });
});
