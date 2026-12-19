// Phase 8, X1 (N1016 - the re-review RX of FR1): the page behind an open dialog stays out of reach - for a screen
// reader's cursor too - whatever opens and closes above it. RR4 made React own `main`'s and the skip link's `inert`
// while the code question is up; a dialog open BEFORE it (a person's drawer) had made them inert as its own, and
// when the question was answered React removed the attribute the drawer still counted on. Through the console: only
// fetch is replaced.
import React from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, sections, signIn } from "./test/server.js";
import { noExplanation } from "./test/explanation.js";  // Phase 9c (C4): the drawer's explanation read
import { fakeMedia } from "./test/window.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
              seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20,
              campaigns_scored: 2 };
const PERSON = { ...ROW, email: "ana.lima@example.test", summary: "", campaigns: [] };
const page = () => [document.querySelector("main"), document.querySelector(".skip-link")];
const ask = (id) => act(() => {
  window.dispatchEvent(new CustomEvent("phish-confirm-again", { detail: { id, sentence: "" } }));
});

describe("the phone drawer holds the page as a dialog does (X1)", () => {
  test("open: main and the skip link are inert; closed: both live", async () => {
    fakeMedia({ phone: true });
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET ${D}/${p}`, NOT_HERE])));
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(screen.getByRole("button", { name: "Menu" }));
    for (const el of page()) expect(el).toHaveAttribute("inert");
    await user.click(screen.getByRole("button", { name: "Close menu" }));
    for (const el of page()) expect(el).not.toHaveAttribute("inert");
  });
});

describe("a dialog under the code question keeps the page out of reach (X1)", () => {
  test("a person's drawer, the code question over it, answered: main and the skip link stay inert until the drawer "
    + "closes - then both are live", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET ${D}/${p}`, NOT_HERE])),
      [`GET ${D}/employees`]: { body: [ROW] }, [`GET ${D}/employees/e1`]: { body: PERSON },
      [`GET ${D}/employees/e1/trend`]: { body: { employee_id: "e1", points: [] } },
      ...noExplanation("t1", "e1"),
      "POST /api/v1/auth/session/confirm": { body: { status: "confirmed" } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog", { name: "Ana Lima" });
    for (const el of page()) expect(el).toHaveAttribute("inert");
    ask(1);
    const question = await screen.findByRole("dialog", { name: "Type your code to go on" });
    await user.type(within(question).getByLabelText("Code from your authenticator app"), "123456");
    await user.click(within(question).getByRole("button", { name: "Go on" }));
    await act(async () => {});
    expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull();
    expect(drawer).toBeInTheDocument();
    for (const el of page()) expect(el).toHaveAttribute("inert");               // the drawer still holds them
    await user.click(within(drawer).getByRole("button", { name: "Close" }));
    for (const el of page()) expect(el).not.toHaveAttribute("inert");
  });

  test("the question answered in another tab (its pause over) works the same", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET ${D}/${p}`, NOT_HERE])),
      [`GET ${D}/employees`]: { body: [ROW] }, [`GET ${D}/employees/e1`]: { body: PERSON },
      [`GET ${D}/employees/e1/trend`]: { body: { employee_id: "e1", points: [] } },
      ...noExplanation("t1", "e1") });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog", { name: "Ana Lima" });
    ask(2);
    await screen.findByRole("dialog", { name: "Type your code to go on" });
    act(() => { window.dispatchEvent(new CustomEvent("phish-confirm-over", { detail: { id: 2 } })); });
    expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull();
    for (const el of page()) expect(el).toHaveAttribute("inert");
    await user.click(within(drawer).getByRole("button", { name: "Close" }));
    for (const el of page()) expect(el).not.toHaveAttribute("inert");
  });
});
